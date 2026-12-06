"""The mode the macOS app uses. Only synthetic databases are ever opened."""
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import wrapped
from imw import contacts, permissions, render
from tests import fixtures
from tests.fixtures import apple_date, build_address_book

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class QuietCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = temp.name
        self.db = os.path.join(self.temp, "synthetic.db")
        self.contacts = os.path.join(self.temp, "AddressBook")
        self.out = os.path.join(self.temp, "run", "story.html")
        build_address_book(self.contacts, [
            dict(first="Zelda", phones=["+15555550100"])])
        # Whatever a test does, these never point at the real files.
        for target, name, value in (
                (permissions, "CHAT_DB_PATH",
                 os.path.join(self.temp, "stand-in.db")),
                (contacts, "DEFAULT_DIR", self.contacts)):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def build(self):
        fixtures.build_db(self.db, [
            dict(date=apple_date(2025, 4, 4, 12), text="private sentence",
                 is_from_me=1)])

    def garbage(self):
        with open(self.db, "wb") as handle:
            handle.write(b"not a database" * 100)

    def main(self, *args):
        """Run in-process; anything interactive fails the test."""
        out, err = io.StringIO(), io.StringIO()
        forbidden = AssertionError("interactive call")
        with mock.patch("builtins.input", side_effect=forbidden) as asked, \
                mock.patch("webbrowser.open", side_effect=forbidden) as web, \
                mock.patch.object(permissions, "_open_settings",
                                  side_effect=forbidden) as settings, \
                contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            code = wrapped.main(["--year", "2025", "--non-interactive"]
                                + list(args))
        for call in (asked, web, settings):
            call.assert_not_called()
        self.assertEqual(out.getvalue(), "")
        return code, err.getvalue()

    def synthetic(self, *extra):
        return self.main("--db", self.db, "--contacts", self.contacts,
                         "--out", self.out, *extra)


class ExitCodeTests(QuietCase):
    def test_codes_are_distinct(self):
        codes = [wrapped.EXIT_OK, wrapped.EXIT_FAILURE, 2,  # 2: bad arguments
                 wrapped.EXIT_NO_ACCESS, wrapped.EXIT_NOT_SET_UP,
                 wrapped.EXIT_CANCELLED]
        self.assertEqual(len(set(codes)), len(codes))

    def test_success_is_silent(self):
        self.build()
        self.assertEqual(self.synthetic(), (wrapped.EXIT_OK, ""))
        with open(self.out, encoding="utf-8") as handle:
            html = handle.read()
        self.assertIn("Zelda", html)
        self.assertNotIn("private sentence", html)

    def test_missing_database(self):
        code, err = self.synthetic()
        self.assertEqual(code, wrapped.EXIT_NOT_SET_UP)
        self.assertIn("No Messages database", err)
        self.assertFalse(os.path.exists(self.out))

    @unittest.skipIf(os.geteuid() == 0, "root can read anything")
    def test_unreadable_database(self):
        self.build()
        os.chmod(self.db, 0)
        code, err = self.synthetic()
        self.assertEqual(code, wrapped.EXIT_NO_ACCESS)
        self.assertIn("Full Disk Access", err)

    def test_permission_lost_while_copying(self):
        self.build()
        with mock.patch("shutil.copyfile", side_effect=PermissionError(
                1, "Operation not permitted")):
            code, _ = self.synthetic()
        self.assertEqual(code, wrapped.EXIT_NO_ACCESS)

    def test_other_failures(self):
        self.garbage()
        self.assertEqual(self.synthetic()[0], wrapped.EXIT_FAILURE)
        os.remove(self.db)
        os.mkdir(self.db)  # not a file
        self.assertEqual(self.synthetic()[0], wrapped.EXIT_FAILURE)

    def test_unwritable_output(self):
        self.build()
        code, err = self.main("--db", self.db, "--contacts", self.contacts,
                              "--out", self.temp)
        self.assertEqual(code, wrapped.EXIT_FAILURE)
        self.assertIn("Could not write the HTML file", err)

    def test_unexpected_error_reveals_only_its_type(self):
        self.build()
        with mock.patch.object(render, "write_html",
                               side_effect=ValueError("Zelda said secrets")):
            code, err = self.synthetic()
        self.assertEqual((code, err),
                         (wrapped.EXIT_FAILURE, "Unexpected error: ValueError\n"))


class RealPathTests(QuietCase):
    """Without --db. The reading is mocked and the path is a stand-in."""

    def check(self, error, platform="darwin"):
        with mock.patch.object(sys, "platform", platform), \
                mock.patch.object(permissions, "_try_read",
                                  side_effect=error) as read:
            code, _ = self.main("--contacts", self.contacts, "--out", self.out)
        return code, read

    def test_no_full_disk_access(self):
        code, read = self.check(PermissionError(1, "Operation not permitted"))
        self.assertEqual(code, wrapped.EXIT_NO_ACCESS)
        read.assert_called_once_with(permissions.CHAT_DB_PATH)

    def test_messages_not_set_up(self):
        self.assertEqual(self.check(FileNotFoundError())[0],
                         wrapped.EXIT_NOT_SET_UP)

    def test_other_read_error(self):
        self.assertEqual(self.check(OSError(5, "Input/output error"))[0],
                         wrapped.EXIT_FAILURE)

    def test_not_macos(self):
        code, read = self.check(None, platform="linux")
        self.assertEqual(code, wrapped.EXIT_FAILURE)
        read.assert_not_called()


class ProcessTests(QuietCase):
    """As the app runs it: a separate process with no terminal."""

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, os.path.join(ROOT, "wrapped.py"), "--year",
             "2025", "--non-interactive", "--db", self.db, "--contacts",
             self.contacts] + list(args),
            stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8",
            timeout=60)

    def test_exit_codes(self):
        result = self.run_cli("--out", self.out)
        self.assertEqual(result.returncode, wrapped.EXIT_NOT_SET_UP)
        self.build()
        result = self.run_cli("--out", self.out)
        self.assertEqual(
            (result.returncode, result.stdout, result.stderr), (0, "", ""))
        self.garbage()
        result = self.run_cli("--out", self.out)
        self.assertEqual(result.returncode, wrapped.EXIT_FAILURE)
        self.assertNotIn("Traceback", result.stderr)

    def test_output_path_is_required(self):
        self.build()
        result = self.run_cli()
        self.assertEqual(result.returncode, 2)
        self.assertIn("--non-interactive needs --out", result.stderr)


if __name__ == "__main__":
    unittest.main()
