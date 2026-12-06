import contextlib
import io
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

from imw import db, permissions
from imw.decode import decode_attributed_body, message_text
from tests import fixtures
from tests.fixtures import apple_date, attributed_body

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read_bytes(path):
    with open(path, "rb") as handle:
        return handle.read()


class TempDirCase(unittest.TestCase):
    timezone = "America/New_York"

    def setUp(self):
        original = os.environ.get("TZ")
        self.addCleanup(self._set_timezone, original)
        self._set_timezone(self.timezone)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = os.path.join(directory.name, "synthetic.db")

    @staticmethod
    def _set_timezone(name):
        if name is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = name
        time.tzset()

    def load(self, messages, year=2025, omit=()):
        fixtures.build_db(self.path, messages, omit)
        with db.open_copy(self.path) as messages_db:
            return messages_db.load_messages(year)


class LoadTests(TempDirCase):
    def test_fields(self):
        message, = self.load([dict(
            date=apple_date(2025, 6, 1, 12), text="hi", is_from_me=1,
            chats=(2,), associated_message_type=2006,
            associated_message_emoji="🎉")])
        self.assertEqual(message.text, "hi")
        self.assertTrue(message.is_from_me)
        self.assertEqual(message.handle_id, "+15555550100")
        self.assertEqual(message.chat_id, 2)
        self.assertEqual(message.chat_identifier, "chat000")
        self.assertEqual(message.chat_display_name, "Synthetic Group")
        self.assertTrue(message.is_group)
        self.assertTrue(message.is_tapback)
        self.assertEqual(message.associated_message_emoji, "🎉")
        self.assertNotIn("+1555", repr(message))

    def test_both_timestamp_units(self):
        messages = self.load([
            dict(date=apple_date(2025, 3, 2, 8, 30), text="ns"),
            dict(date=apple_date(2025, 3, 1, 8, 30, nanos=False), text="s"),
        ])
        self.assertEqual([m.text for m in messages], ["s", "ns"])
        self.assertEqual(
            [m.date.strftime("%Y-%m-%d %H:%M") for m in messages],
            ["2025-03-01 08:30", "2025-03-02 08:30"])

    def _check_boundaries(self):
        for nanos in (True, False):
            with self.subTest(nanos=nanos):
                if os.path.exists(self.path):
                    os.remove(self.path)
                messages = self.load([
                    dict(date=apple_date(2024, 12, 31, 23, 59, 59,
                                         nanos=nanos), text="before"),
                    dict(date=apple_date(2025, 1, 1, nanos=nanos),
                         text="first"),
                    dict(date=apple_date(2025, 12, 31, 23, 59, 59,
                                         nanos=nanos), text="last"),
                    dict(date=apple_date(2026, 1, 1, nanos=nanos),
                         text="after"),
                ])
                self.assertEqual([m.text for m in messages], ["first", "last"])
                self.assertEqual([m.date.year for m in messages], [2025, 2025])

    def test_year_boundaries_west_of_utc(self):
        self._check_boundaries()

    def test_year_boundaries_east_of_utc(self):
        self._set_timezone("Asia/Tokyo")
        self._check_boundaries()

    def test_last_nanosecond_stays_in_year(self):
        message, = self.load([dict(date=apple_date(2026, 1, 1) - 1)])
        self.assertEqual(message.date.year, 2025)

    def test_default_year_is_current(self):
        year = time.localtime().tm_year
        message, = self.load(
            [dict(date=apple_date(year, 1, 1, 12))], year=None)
        self.assertEqual(message.date.year, year)

    def test_null_and_zero_dates_skipped(self):
        # 2001 is the year a zero date would otherwise fall near.
        self._set_timezone("UTC")
        self.assertEqual(
            self.load([dict(date=None), dict(date=0)], year=2001), [])

    def test_duplicate_chat_join(self):
        messages = self.load(
            [dict(date=apple_date(2025, 5, 5), chats=(2, 1, 1))])
        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0].chat_id, 1)

    def test_system_events_excluded_and_tapbacks_kept(self):
        when = apple_date(2025, 5, 5)
        messages = self.load([
            dict(date=when, item_type=1),
            dict(date=when, associated_message_type=2000),
            dict(date=when, associated_message_type=3001),
        ])
        self.assertEqual(
            [m.associated_message_type for m in messages], [2000, 3001])

    def test_missing_handle(self):
        message, = self.load(
            [dict(date=apple_date(2025, 5, 5), handle_id=0)])
        self.assertIsNone(message.handle_id)

    def test_missing_optional_columns(self):
        message, = self.load(
            [dict(date=apple_date(2025, 5, 5), text="old")],
            omit=("associated_message_emoji", "associated_message_type",
                  "attributedBody", "item_type"))
        self.assertEqual(message.text, "old")
        self.assertIsNone(message.associated_message_emoji)
        self.assertEqual(message.associated_message_type, 0)

    def test_missing_required_column(self):
        fixtures.build_db(self.path, omit=("date",))
        with db.open_copy(self.path) as messages_db:
            with self.assertRaises(db.SchemaError):
                messages_db.load_messages(2025)

    def test_attributed_body_fallback(self):
        message, = self.load([dict(
            date=apple_date(2025, 5, 5), text="",
            attributedBody=attributed_body("from blob 👋"))])
        self.assertEqual(message.text, "from blob 👋")
        self.assertTrue(message.from_attributed_body)

    def test_invalid_utf8_in_text_column(self):
        fixtures.build_db(self.path, [dict(date=apple_date(2025, 5, 5))])
        with contextlib.closing(sqlite3.connect(self.path)) as conn:
            conn.execute("UPDATE message SET text = CAST(X'6869FF' AS TEXT)")
            conn.commit()
        with db.open_copy(self.path) as messages_db:
            message, = messages_db.load_messages(2025)
        self.assertEqual(message.text, "hi�")


class CopyTests(TempDirCase):
    def test_reads_rows_that_exist_only_in_wal(self):
        writer = sqlite3.connect(self.path)
        self.addCleanup(writer.close)
        writer.execute("PRAGMA journal_mode=WAL")
        writer.execute("PRAGMA wal_autocheckpoint=0")
        fixtures.create_schema(writer)
        writer.commit()
        writer.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        fixtures.add_message(writer, date=apple_date(2025, 7, 1), text="wal")
        writer.commit()  # committed to the WAL, not checkpointed

        # Prove the main file alone does not contain the row.
        alone = self.path + ".main-only"
        with open(alone, "wb") as handle:
            handle.write(read_bytes(self.path))
        with db.open_copy(alone) as messages_db:
            self.assertEqual(messages_db.load_messages(2025), [])

        names = [self.path, self.path + "-wal", self.path + "-shm"]
        before = [read_bytes(name) for name in names]
        with db.open_copy(self.path) as messages_db:
            self.assertNotEqual(messages_db.path, self.path)
            messages = messages_db.load_messages(2025)
        self.assertEqual([m.text for m in messages], ["wal"])
        self.assertEqual([read_bytes(name) for name in names], before)

    def test_cleanup_after_exception(self):
        fixtures.build_db(self.path)
        with self.assertRaises(RuntimeError):
            with db.open_copy(self.path) as messages_db:
                copy, conn = messages_db.path, messages_db.conn
                self.assertTrue(os.path.exists(copy))
                raise RuntimeError("boom")
        self.assertFalse(os.path.exists(os.path.dirname(copy)))
        with self.assertRaises(sqlite3.ProgrammingError):
            conn.execute("SELECT 1")

    def test_cleanup_after_failed_copy(self):
        made = []
        real = tempfile.mkdtemp

        def record(*args, **kwargs):
            made.append(real(*args, **kwargs))
            return made[-1]

        with mock.patch("tempfile.mkdtemp", record):
            with self.assertRaises(FileNotFoundError):
                with db.open_copy(self.path):
                    pass
        self.assertEqual(len(made), 1)
        self.assertFalse(os.path.exists(made[0]))


class DecodeTests(unittest.TestCase):
    def test_all_length_encodings(self):
        for width, text in ((1, "short"), (3, "m" * 300), (5, "L" * 70000)):
            with self.subTest(width=width):
                blob = attributed_body(text, width)
                self.assertEqual(decode_attributed_body(blob), text)

    def test_non_ascii(self):
        for text in ("héllo wörld", "こんにちは", "👨‍👩‍👧 🇮🇳", "é" * 100):
            with self.subTest(text=text):
                self.assertEqual(
                    decode_attributed_body(attributed_body(text)), text)

    def test_truncated_blobs_return_none(self):
        for width, text in ((1, "hello 👋"), (3, "x" * 200), (5, "y" * 200)):
            blob = attributed_body(text, width)
            end = blob.index(text.encode("utf-8")) + len(text.encode("utf-8"))
            for cut in range(end):
                self.assertIsNone(decode_attributed_body(blob[:cut]))

    def test_malformed_blobs_return_none(self):
        for blob in (None, b"", b"garbage", "NSString+", b"NSString",
                     b"NSString+", b"NSString+\x83abc", b"NSString+\x02\xff\xfe",
                     b"NSString+\x82\xff\xff\xff\xffabc"):
            with self.subTest(blob=blob):
                self.assertIsNone(decode_attributed_body(blob))

    def test_attachment_placeholder(self):
        self.assertEqual(message_text("a￼b", None), ("ab", False))
        self.assertEqual(message_text("￼", None), (None, False))
        self.assertEqual(
            message_text(None, attributed_body("￼caption")),
            ("caption", True))

    def test_text_column_preferred(self):
        self.assertEqual(
            message_text("column", attributed_body("blob")), ("column", False))


class CommandLineTests(TempDirCase):
    def run_cli(self, *args):
        # Always a synthetic (here nonexistent) contacts directory.
        return subprocess.run(
            [sys.executable, os.path.join(ROOT, "wrapped.py"),
             "--contacts", self.path + ".no-contacts",
             "--no-open", "--out", self.path + ".html"] + list(args),
            capture_output=True, encoding="utf-8")

    def test_prints_only_aggregates(self):
        when = apple_date(2025, 4, 4, 12)
        fixtures.build_db(self.path, [
            dict(date=when, text="SECRET", is_from_me=1),
            dict(date=when, attributedBody=attributed_body("HIDDEN"),
                 chats=(2,)),
            dict(date=when),
            dict(date=when, text="SECRET", associated_message_type=2000),
        ])
        result = self.run_cli("--year", "2025", "--db", self.path)
        self.assertEqual(result.returncode, 0, result.stderr)
        summary = result.stdout.split("\niMessage stats for")[0]
        counts = dict(
            (label.strip(), value.strip()) for label, value in
            (line.split(":", 1) for line in summary.splitlines()[1:]
             if line.startswith("  ")))
        self.assertEqual(counts, {
            "Total messages (excluding Tapbacks)": "3",
            "Sent": "1",
            "Received": "2",
            "Group chats": "1",
            "1-on-1 chats": "2",
            "Decoded from attributedBody": "1",
            "No text": "1",
            "Tapbacks (counted separately)": "1",
            "First message date": "2025-04-04",
            "Last message date": "2025-04-04",
            "Contact databases loaded": "0",
            "Unique handles": "1",
            "Handles resolved to names": "0",
        })
        for private in ("SECRET", "HIDDEN", "5555550100", "Synthetic Group"):
            self.assertNotIn(private, summary + result.stderr)
        # Message bodies appear nowhere; signature words are lowercased.
        for body in ("SECRET", "HIDDEN"):
            self.assertNotIn(body, result.stdout)

    def test_empty_year(self):
        fixtures.build_db(self.path)
        result = self.run_cli("--year", "2025", "--db", self.path)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_bad_database(self):
        with open(self.path, "wb") as handle:
            handle.write(b"not a database" * 100)
        for path in (self.path, self.path + ".missing"):
            result = self.run_cli("--db", path)
            self.assertEqual(result.returncode, 1)
            self.assertNotIn("Traceback", result.stderr)


class PermissionTests(unittest.TestCase):
    """The file is never touched: reading, `open` and input are all mocked."""

    def check(self, read, answers=()):
        with mock.patch.object(sys, "platform", "darwin"), \
                mock.patch.object(permissions, "_try_read", side_effect=read), \
                mock.patch.object(permissions, "_open_settings") as settings, \
                mock.patch("builtins.input", side_effect=list(answers)), \
                contextlib.redirect_stdout(io.StringIO()):
            return permissions.ensure_access("synthetic"), settings

    def test_retry_after_grant(self):
        path, settings = self.check([PermissionError(), None], [""])
        self.assertEqual(path, "synthetic")
        settings.assert_called_once_with()

    def test_quit_eof_and_interrupt_exit_cleanly(self):
        for answer in ("q", EOFError(), KeyboardInterrupt()):
            with self.subTest(answer=answer), self.assertRaises(SystemExit):
                self.check([PermissionError()], [answer])

    def test_missing_file(self):
        with self.assertRaises(SystemExit) as caught:
            self.check([FileNotFoundError()])
        self.assertIn("No Messages database", str(caught.exception))

    def test_not_macos(self):
        with mock.patch.object(sys, "platform", "linux"):
            with self.assertRaises(SystemExit) as caught:
                permissions.ensure_access("synthetic")
        self.assertIn("macOS", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
