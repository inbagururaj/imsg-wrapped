import contextlib
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import wrapped
from imw import contacts
from tests import fixtures
from tests.fixtures import apple_date, build_address_book

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read_bytes(path):
    with open(path, "rb") as handle:
        return handle.read()


class ContactsCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = temp.name
        self.directory = os.path.join(self.temp, "AddressBook")

    def book(self, *records):
        build_address_book(self.directory, records)
        return contacts.load(self.directory)


class MatchingTests(ContactsCase):
    def test_formatted_and_country_code_numbers(self):
        book = self.book(
            dict(first="Plus", phones=["+1 (555) 555-0101"]),
            dict(first="Bare", phones=["555.555.0102"]))
        for handle in ("+15555550101", "5555550101", "1-555-555-0101"):
            self.assertEqual(book.resolve(handle), "Plus")
        self.assertEqual(book.resolve("+15555550102"), "Bare")
        self.assertEqual(book.resolve("+15555550199"), "+15555550199")

    def test_short_codes_need_exact_match(self):
        book = self.book(
            dict(first="Short", phones=["555-123"]),
            dict(first="Long", phones=["+15555550103"]))
        self.assertEqual(book.resolve("555123"), "Short")
        for handle in ("55123", "1555123", "5550103", "0103", "AB-555123"):
            self.assertEqual(book.resolve(handle), handle)

    def test_email_case_and_whitespace(self):
        book = self.book(dict(first="Mail", emails=["  Some.One@Example.COM "]))
        self.assertEqual(book.resolve("some.one@example.com"), "Mail")
        self.assertEqual(book.resolve(" SOME.ONE@EXAMPLE.COM"), "Mail")
        self.assertEqual(book.resolve("other@example.com"),
                         "other@example.com")

    def test_unusable_handles_and_values(self):
        book = self.book(
            dict(first="Empty", phones=["", "n/a", None], emails=["  ", None]))
        for handle in (None, "", "   ", "n/a", "urn:biz:0000"):
            self.assertEqual(book.resolve(handle), handle)
        self.assertEqual(book.databases_loaded, 1)

    def test_name_preference(self):
        book = self.book(
            dict(first="First", last="Last", nickname="Nick",
                 organization="Org", phones=["5555550001"]),
            dict(first=" First ", last="Last", nickname="  ",
                 organization="Org", phones=["5555550002"]),
            dict(first="Only", phones=["5555550003"]),
            dict(last="Surname", phones=["5555550004"]),
            dict(organization="Org", phones=["5555550005"]),
            dict(phones=["5555550006"]))
        self.assertEqual(
            [book.resolve("555555000%d" % n) for n in range(1, 7)],
            ["Nick", "First Last", "Only", "Surname", "Org", "5555550006"])


class SourceTests(ContactsCase):
    def test_merges_sources_with_colliding_primary_keys(self):
        build_address_book(self.directory, [
            dict(pk=1, first="Root", phones=["5555550001"])])
        build_address_book(self.directory, [
            dict(pk=1, first="Alpha", phones=["5555550002"])], source="A")
        build_address_book(self.directory, [
            dict(pk=1, first="Beta", emails=["beta@example.com"])],
            source="B")
        book = contacts.load(self.directory)
        self.assertEqual(book.databases_loaded, 3)
        self.assertEqual(book.resolve("5555550001"), "Root")
        self.assertEqual(book.resolve("5555550002"), "Alpha")
        self.assertEqual(book.resolve("beta@example.com"), "Beta")

    def test_sources_without_root_database(self):
        build_address_book(self.directory, [
            dict(first="Only", phones=["5555550001"])], source="A")
        os.makedirs(os.path.join(self.directory, "Sources", "empty"))
        self.assertEqual(contacts.load(self.directory).databases_loaded, 1)

    def test_conflicting_names_are_deterministic(self):
        for number, order in enumerate((("Zed", "amy"), ("amy", "Zed"))):
            with self.subTest(order=order):
                directory = os.path.join(self.temp, str(number))
                for source, name in zip("AB", order):
                    build_address_book(directory, [
                        dict(first=name, phones=["+1 555 555 0001"]),
                        dict(first=name + " same file",
                             emails=["x@example.com"]),
                        dict(first="Common", emails=["x@example.com"]),
                    ], source=source)
                book = contacts.load(directory)
                self.assertEqual(book.resolve("5555550001"), "amy")
                self.assertEqual(book.resolve("x@example.com"),
                                 "amy same file")


class FailureTests(ContactsCase):
    def test_missing_directory_and_none(self):
        for directory in (self.directory, None):
            book = contacts.load(directory)
            self.assertEqual(book.databases_loaded, 0)
            self.assertEqual(book.resolve("5555550001"), "5555550001")
            self.assertIsNone(book.resolve(None))

    def test_bad_databases_are_skipped(self):
        build_address_book(self.directory, [
            dict(first="Good", phones=["5555550001"])], source="good")

        def path_for(source):
            folder = os.path.join(self.directory, "Sources", source)
            os.makedirs(folder)
            return os.path.join(folder, contacts.DATABASE_NAME)

        with open(path_for("corrupt"), "wb") as handle:
            handle.write(b"not a database" * 100)
        with contextlib.closing(sqlite3.connect(path_for("schema"))) as conn:
            # One expected table is not enough, and contributes nothing.
            conn.executescript("""
                CREATE TABLE ZABCDRECORD (Z_PK INTEGER PRIMARY KEY,
                    ZFIRSTNAME, ZLASTNAME, ZNICKNAME, ZORGANIZATION);
            """)
        os.makedirs(path_for("directory"))  # a folder where the file should be
        with open(os.path.join(self.directory, contacts.DATABASE_NAME),
                  "wb") as handle:
            handle.write(b"SQLite format 3\x00" + b"\xff" * 200)

        book = contacts.load(self.directory)
        self.assertEqual(book.databases_loaded, 1)
        self.assertEqual(book.resolve("5555550001"), "Good")

    def test_unreadable_database_is_skipped(self):
        build_address_book(self.directory)
        with mock.patch("shutil.copyfile", side_effect=PermissionError):
            self.assertEqual(contacts.load(self.directory).databases_loaded, 0)

    def test_invalid_utf8_name(self):
        path = build_address_book(self.directory, [
            dict(first="x", phones=["5555550001"])])
        with contextlib.closing(sqlite3.connect(path)) as conn:
            conn.execute(
                "UPDATE ZABCDRECORD SET ZFIRSTNAME = CAST(X'41FF' AS TEXT)")
            conn.commit()
        self.assertEqual(
            contacts.load(self.directory).resolve("5555550001"), "A�")


class CopyTests(ContactsCase):
    def test_reads_wal_from_copy_and_cleans_up(self):
        path = build_address_book(self.directory)
        writer = sqlite3.connect(path)
        self.addCleanup(writer.close)
        writer.execute("PRAGMA journal_mode=WAL")
        writer.execute("PRAGMA wal_autocheckpoint=0")
        writer.execute("INSERT INTO ZABCDRECORD (Z_PK, ZFIRSTNAME) "
                       "VALUES (1, 'Wal')")
        writer.execute("INSERT INTO ZABCDPHONENUMBER (ZOWNER, ZFULLNUMBER) "
                       "VALUES (1, '5555550001')")
        writer.commit()
        names = [path, path + "-wal", path + "-shm"]
        before = [read_bytes(name) for name in names]

        made, opened = [], []
        real_mkdtemp, real_connect = tempfile.mkdtemp, sqlite3.connect

        def mkdtemp(*args, **kwargs):
            made.append(real_mkdtemp(*args, **kwargs))
            return made[-1]

        def connect(target, *args, **kwargs):
            opened.append(target)
            return real_connect(target, *args, **kwargs)

        with mock.patch("tempfile.mkdtemp", mkdtemp), \
                mock.patch("sqlite3.connect", connect):
            book = contacts.load(self.directory)
        self.assertEqual(book.resolve("5555550001"), "Wal")
        self.assertEqual([read_bytes(name) for name in names], before)
        self.assertEqual(len(opened), 1)
        self.assertEqual(os.path.dirname(opened[0]), made[-1])
        self.assertFalse(any(os.path.exists(folder) for folder in made))

    def test_cleanup_after_corrupt_database(self):
        os.makedirs(self.directory)
        with open(os.path.join(self.directory, contacts.DATABASE_NAME),
                  "wb") as handle:
            handle.write(b"not a database" * 100)
        made = []
        real = tempfile.mkdtemp

        def record(*args, **kwargs):
            made.append(real(*args, **kwargs))
            return made[-1]

        with mock.patch("tempfile.mkdtemp", record):
            contacts.load(self.directory)
        self.assertTrue(made)
        self.assertFalse(any(os.path.exists(folder) for folder in made))


class DirectoryChoiceTests(unittest.TestCase):
    """Pure path selection; nothing is read."""

    def test_choice(self):
        choose = wrapped.contacts_directory
        self.assertIsNone(choose("synthetic.db", None))
        self.assertEqual(choose("synthetic.db", "book"), "book")
        self.assertEqual(choose(None, "book"), "book")
        self.assertEqual(choose(None, None), contacts.DEFAULT_DIR)


class CommandLineTests(ContactsCase):
    def run_cli(self, contacts_path):
        database = os.path.join(self.temp, "synthetic.db")
        when = apple_date(2025, 4, 4, 12)
        fixtures.build_db(database, [
            dict(date=when, text="SECRET"),
            dict(date=when, handle_id=1, chats=(2,)),
            dict(date=when, handle_id=2),
            dict(date=when, handle_id=3),
            dict(date=when, handle_id=0),
            dict(date=apple_date(2024, 4, 4), handle_id=4),  # another year
        ])
        with contextlib.closing(sqlite3.connect(database)) as conn:
            conn.executemany("INSERT INTO handle VALUES (?, ?)", [
                (2, "private@example.com"), (3, "+15555550177"),
                (4, "+15555550188")])
            conn.commit()
        result = subprocess.run(
            [sys.executable, os.path.join(ROOT, "wrapped.py"), "--year",
             "2025", "--db", database, "--contacts", contacts_path,
             "--no-open", "--out", os.path.join(self.temp, "story.html")],
            capture_output=True, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stderr)
        # The stats that follow the summary are allowed to name people.
        summary = result.stdout.split("\niMessage stats for")[0]
        self.assertNotIn("SECRET", result.stdout)
        output = summary + result.stderr
        for private in ("Zelda", "Quimby", "Acme", "SECRET", "private",
                        "example.com", "555555", "0100", "0177"):
            self.assertNotIn(private, output)
        return summary

    def counts(self, output):
        return dict(
            (label.strip(), value.strip()) for label, value in
            (line.split(":", 1) for line in output.splitlines()
             if line.startswith("  ")))

    def test_prints_counts_without_private_data(self):
        build_address_book(self.directory, [
            dict(first="Zelda", last="Quimby", phones=["(555) 555-0100"]),
            dict(organization="Acme", emails=["Private@Example.com"]),
            dict(first="Zelda", phones=["+15555550188"]),
        ])
        output = self.run_cli(self.directory)
        counts = self.counts(output)
        self.assertEqual(counts["Contact databases loaded"], "1")
        self.assertEqual(counts["Unique handles"], "3")
        self.assertEqual(counts["Handles resolved to names"], "2")
        self.assertNotIn("numbers will be shown", output)

    def test_no_readable_contacts(self):
        output = self.run_cli(self.directory)
        counts = self.counts(output)
        self.assertEqual(counts["Contact databases loaded"], "0")
        self.assertEqual(counts["Handles resolved to names"], "0")
        self.assertEqual(output.count("numbers will be shown instead"), 1)


if __name__ == "__main__":
    unittest.main()
