"""Resolve message handles to names using copies of AddressBook databases."""
import os
import re
import sqlite3

from .db import sqlite_copy

DEFAULT_DIR = os.path.expanduser("~/Library/Application Support/AddressBook")
DATABASE_NAME = "AddressBook-v22.abcddb"
PHONE_DIGITS = 10


def phone_key(number):
    """The last 10 digits, or all of them for shorter numbers (short codes)."""
    digits = re.sub(r"[^0-9]", "", number)
    return digits[-PHONE_DIGITS:] or None


def email_key(address):
    return address.strip().lower() or None


def handle_key(handle):
    """The lookup key for a message handle, or None if it cannot match."""
    if "@" in handle:
        return email_key(handle)
    # Sender IDs such as "AB-SHOP12" are not phone numbers; their digits must
    # not be matched against short codes.
    if re.search(r"[A-Za-z]", handle):
        return None
    return phone_key(handle)


def _text(value):
    return value.strip() if isinstance(value, str) else ""


def _display_name(first, last, nickname, organization):
    full = " ".join(part for part in (_text(first), _text(last)) if part)
    return _text(nickname) or full or _text(organization) or None


def _read_database(path):
    """Return ([(key, name)], personal name parts) for one database.

    The parts are every first name, last name and nickname. Z_PK is only unique
    within a database.
    """
    with sqlite_copy(path) as (conn, _):
        names = {}
        parts = set()
        for pk, *fields in conn.execute(
                "SELECT Z_PK, ZFIRSTNAME, ZLASTNAME, ZNICKNAME, ZORGANIZATION "
                "FROM ZABCDRECORD"):
            parts.update(filter(None, map(_text, fields[:3])))
            name = _display_name(*fields)
            if name:
                names[pk] = name

        pairs = []
        for query, make_key in (
                ("SELECT ZOWNER, ZFULLNUMBER FROM ZABCDPHONENUMBER",
                 phone_key),
                ("SELECT ZOWNER, ZADDRESS FROM ZABCDEMAILADDRESS",
                 email_key)):
            for owner, value in conn.execute(query):
                if owner in names and isinstance(value, str):
                    key = make_key(value)
                    if key:
                        pairs.append((key, names[owner]))
        return pairs, parts


def _database_paths(directory):
    paths = [os.path.join(directory, DATABASE_NAME)]
    sources = os.path.join(directory, "Sources")
    try:
        entries = sorted(os.listdir(sources))
    except OSError:
        entries = []
    paths += [os.path.join(sources, entry, DATABASE_NAME) for entry in entries]
    return paths


class Contacts:
    def __init__(self, names=None, databases_loaded=0, name_parts=None):
        self._names = names or {}
        self.databases_loaded = databases_loaded
        # What people are called, whether or not they can be messaged.
        self.name_parts = frozenset(
            self._names.values() if name_parts is None else name_parts)

    def lookup(self, handle):
        """The name for a handle, or None if unknown."""
        if handle is None:
            return None
        key = handle_key(handle)
        return self._names.get(key) if key else None

    def resolve(self, handle):
        """The name for a handle, or the handle itself if unknown or None."""
        name = self.lookup(handle)
        return handle if name is None else name


def load(directory):
    """Merge every readable database under `directory` (None reads nothing).

    Databases that are missing, unreadable, corrupt, or have an unexpected
    schema are skipped. Errors are not reported: they could quote private data.
    """
    names = {}
    parts = set()
    loaded = 0
    for path in _database_paths(directory) if directory is not None else []:
        try:
            pairs, found = _read_database(path)
        except (OSError, sqlite3.Error):
            continue
        loaded += 1
        parts |= found
        for key, name in pairs:
            # Conflicts: the alphabetically first name wins, whatever order
            # the databases and rows are read in.
            if key in names:
                name = min(name, names[key], key=lambda n: (n.lower(), n))
            names[key] = name
    return Contacts(names, loaded, parts)
