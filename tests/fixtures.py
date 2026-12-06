"""Synthetic databases. Nothing here comes from real data."""
import os
import sqlite3
from datetime import datetime

from imw.contacts import DATABASE_NAME
from imw.db import APPLE_EPOCH_OFFSET, NANOSECONDS

MESSAGE_COLUMNS = {
    "text": "TEXT",
    "attributedBody": "BLOB",
    "handle_id": "INTEGER DEFAULT 0",
    "date": "INTEGER",
    "is_from_me": "INTEGER DEFAULT 0",
    "item_type": "INTEGER DEFAULT 0",
    "associated_message_type": "INTEGER DEFAULT 0",
    "associated_message_emoji": "TEXT",
    "guid": "TEXT",
    "associated_message_guid": "TEXT",
}


def apple_date(*parts, nanos=True):
    """A message.date value for a local wall-clock time."""
    seconds = int(datetime(*parts).timestamp()) - APPLE_EPOCH_OFFSET
    return seconds * NANOSECONDS if nanos else seconds


def attributed_body(text, width=None):
    """A minimal typedstream-like blob. width forces a 1, 3 or 5 byte length."""
    data = text.encode("utf-8")
    size = len(data)
    if width is None:
        width = 1 if size < 0x80 else 3 if size <= 0xFFFF else 5
    if width == 1:
        length = bytes([size])
    elif width == 3:
        length = b"\x81" + size.to_bytes(2, "little")
    else:
        length = b"\x82" + size.to_bytes(4, "little")
    return (b"\x04\x0bstreamtyped\x81\xe8\x03\x84\x01@\x84\x84\x84\x12"
            b"NSAttributedString\x00\x84\x84\x08NSObject\x00\x85\x92\x84\x84"
            b"\x84\x08NSString\x01\x94\x84\x01+" + length + data +
            b"\x86\x84\x02iI\x01")


def create_schema(conn, omit=()):
    columns = ", ".join(
        "%s %s" % item for item in MESSAGE_COLUMNS.items()
        if item[0] not in omit
    )
    conn.executescript("""
        CREATE TABLE message (ROWID INTEGER PRIMARY KEY, %s);
        CREATE TABLE handle (ROWID INTEGER PRIMARY KEY, id TEXT);
        CREATE TABLE chat (ROWID INTEGER PRIMARY KEY, chat_identifier TEXT,
                           display_name TEXT, style INTEGER);
        CREATE TABLE chat_message_join (chat_id INTEGER, message_id INTEGER);
        CREATE TABLE chat_handle_join (chat_id INTEGER, handle_id INTEGER);
        INSERT INTO chat_handle_join VALUES (1, 1);
        INSERT INTO chat_handle_join VALUES (2, 1);
        INSERT INTO handle VALUES (1, '+15555550100');
        INSERT INTO chat VALUES (1, '+15555550100', '', 45);
        INSERT INTO chat VALUES (2, 'chat000', 'Synthetic Group', 43);
    """ % columns)


def add_message(conn, chats=(1,), **values):
    values.setdefault("handle_id", 1)
    names = ", ".join(values)
    marks = ", ".join("?" * len(values))
    rowid = conn.execute(
        "INSERT INTO message (%s) VALUES (%s)" % (names, marks),
        list(values.values()),
    ).lastrowid
    conn.executemany("INSERT INTO chat_message_join VALUES (?, ?)",
                     [(chat, rowid) for chat in chats])
    return rowid


def build_db(path, messages=(), omit=()):
    """Create a database; each message is a dict of add_message arguments."""
    conn = sqlite3.connect(path)
    try:
        create_schema(conn, omit)
        for message in messages:
            add_message(conn, **message)
        conn.commit()
    finally:
        conn.close()


def build_address_book(directory, records=(), source=None):
    """Create a synthetic AddressBook database and return its path.

    Each record is a dict with optional pk, first, last, nickname,
    organization, phones and emails. source names a Sources/ subfolder.
    """
    if source is not None:
        directory = os.path.join(directory, "Sources", source)
    os.makedirs(directory, exist_ok=True)
    path = os.path.join(directory, DATABASE_NAME)
    conn = sqlite3.connect(path)
    try:
        conn.executescript("""
            CREATE TABLE ZABCDRECORD (Z_PK INTEGER PRIMARY KEY,
                ZFIRSTNAME TEXT, ZLASTNAME TEXT, ZNICKNAME TEXT,
                ZORGANIZATION TEXT);
            CREATE TABLE ZABCDPHONENUMBER (Z_PK INTEGER PRIMARY KEY,
                ZOWNER INTEGER, ZFULLNUMBER TEXT);
            CREATE TABLE ZABCDEMAILADDRESS (Z_PK INTEGER PRIMARY KEY,
                ZOWNER INTEGER, ZADDRESS TEXT);
        """)
        for record in records:
            pk = conn.execute(
                "INSERT INTO ZABCDRECORD VALUES (?, ?, ?, ?, ?)",
                [record.get(key) for key in
                 ("pk", "first", "last", "nickname", "organization")],
            ).lastrowid
            for table, column, key in (
                    ("ZABCDPHONENUMBER", "ZFULLNUMBER", "phones"),
                    ("ZABCDEMAILADDRESS", "ZADDRESS", "emails")):
                conn.executemany(
                    "INSERT INTO %s (ZOWNER, %s) VALUES (?, ?)"
                    % (table, column),
                    [(pk, value) for value in record.get(key, ())])
        conn.commit()
    finally:
        conn.close()
    return path
