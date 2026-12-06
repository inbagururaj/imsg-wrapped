"""Read messages from a temporary copy of a Messages database."""
import contextlib
import os
import shutil
import sqlite3
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional, Tuple

from .decode import message_text

APPLE_EPOCH_OFFSET = 978307200  # 2001-01-01 UTC as a Unix timestamp
NANOSECONDS = 10 ** 9
# Larger values are nanoseconds. As seconds this would be past the year 5000;
# as nanoseconds it is only 100 seconds after the 2001 epoch.
NANOSECOND_THRESHOLD = 10 ** 11
GROUP_CHAT_STYLE = 43

REQUIRED_COLUMNS = {
    "message": ("date", "is_from_me", "text", "handle_id"),
    "chat": (),
    "handle": ("id",),
    "chat_message_join": ("chat_id", "message_id"),
}


class SchemaError(Exception):
    """The database lacks a table or column that is needed."""


@dataclass
class Message:
    # Personal fields are left out of repr so they cannot leak into logs.
    rowid: int
    date: datetime  # timezone-aware, local time
    is_from_me: bool
    text: Optional[str] = field(repr=False)
    handle_id: Optional[str] = field(repr=False)  # phone number or email
    chat_id: int
    chat_identifier: Optional[str] = field(repr=False)
    chat_display_name: Optional[str] = field(repr=False)
    is_group: bool
    associated_message_type: int
    associated_message_emoji: Optional[str] = field(repr=False)
    from_attributed_body: bool = False
    guid: Optional[str] = field(default=None, repr=False)
    # For Tapbacks: which message (and part of it) was reacted to.
    associated_message_guid: Optional[str] = field(default=None, repr=False)
    # Handles in the chat according to chat_handle_join; excludes me.
    chat_participants: Tuple[str, ...] = field(default=(), repr=False)

    @property
    def is_tapback(self):
        # 2000s add a Tapback, 3000s remove one.
        return 2000 <= self.associated_message_type < 4000


def apple_to_local(raw):
    """Convert a message.date value (seconds or nanoseconds) to local time."""
    if raw >= NANOSECOND_THRESHOLD:
        seconds, nanos = divmod(int(raw), NANOSECONDS)
    else:
        seconds, nanos = int(raw), 0
    local = datetime.fromtimestamp(APPLE_EPOCH_OFFSET + seconds)
    # Integer math: float rounding could push a message into the next year.
    return local.replace(microsecond=nanos // 1000).astimezone()


def _year_bounds(year):
    """Start and end of a local-time year, in seconds since the Apple epoch."""
    return tuple(
        int(datetime(y, 1, 1).timestamp()) - APPLE_EPOCH_OFFSET
        for y in (year, year + 1)
    )


def _columns(conn, table):
    return {row[1] for row in conn.execute("PRAGMA table_info(%s)" % table)}


class MessagesDB:
    def __init__(self, conn, path):
        self.conn = conn
        self.path = path  # the temporary copy

    def _participants(self):
        """{chat ROWID: sorted handles}; empty if the schema lacks them."""
        if not {"chat_id", "handle_id"} <= _columns(self.conn,
                                                    "chat_handle_join"):
            return {}
        chats = {}
        for chat_id, handle in self.conn.execute(
                "SELECT j.chat_id, h.id FROM chat_handle_join AS j "
                "JOIN handle AS h ON h.ROWID = j.handle_id"):
            if handle:
                chats.setdefault(chat_id, set()).add(handle)
        return {chat: tuple(sorted(found)) for chat, found in chats.items()}

    def load_messages(self, year: Optional[int] = None) -> List[Message]:
        """Load one local-time year of messages, oldest first."""
        if year is None:
            year = datetime.now().year

        columns = {t: _columns(self.conn, t) for t in REQUIRED_COLUMNS}
        for table, required in REQUIRED_COLUMNS.items():
            if not columns[table]:
                raise SchemaError("missing table: %s" % table)
            for name in required:
                if name not in columns[table]:
                    raise SchemaError("missing column: %s.%s" % (table, name))

        def optional(table, alias, name):
            return "%s.%s" % (alias, name) if name in columns[table] else "NULL"

        participants = self._participants()
        item_filter = (
            "AND COALESCE(m.item_type, 0) = 0"
            if "item_type" in columns["message"] else ""
        )
        query = """
            SELECT m.ROWID, m.date, m.is_from_me, m.text, {body},
                   h.id, c.ROWID, {identifier}, {display_name}, {style},
                   {assoc_type}, {assoc_emoji}, {guid}, {assoc_guid}
            FROM message AS m
            JOIN (
                -- one chat per message: the lowest chat ROWID
                SELECT j.message_id, MIN(j.chat_id) AS chat_id
                FROM chat_message_join AS j
                JOIN chat ON chat.ROWID = j.chat_id
                GROUP BY j.message_id
            ) AS link ON link.message_id = m.ROWID
            JOIN chat AS c ON c.ROWID = link.chat_id
            LEFT JOIN handle AS h ON h.ROWID = m.handle_id
            WHERE m.date != 0
              AND (
                (m.date < :threshold AND m.date >= :start AND m.date < :end)
                OR (m.date >= :threshold
                    AND m.date >= :start_ns AND m.date < :end_ns)
              )
              {item_filter}
            ORDER BY CASE WHEN m.date >= :threshold
                          THEN m.date / 1000000000 ELSE m.date END, m.ROWID
        """.format(
            body=optional("message", "m", "attributedBody"),
            identifier=optional("chat", "c", "chat_identifier"),
            display_name=optional("chat", "c", "display_name"),
            style=optional("chat", "c", "style"),
            assoc_type=optional("message", "m", "associated_message_type"),
            assoc_emoji=optional("message", "m", "associated_message_emoji"),
            guid=optional("message", "m", "guid"),
            assoc_guid=optional("message", "m", "associated_message_guid"),
            item_filter=item_filter,
        )
        start, end = _year_bounds(year)
        params = {
            "threshold": NANOSECOND_THRESHOLD,
            "start": start,
            "end": end,
            "start_ns": start * NANOSECONDS,
            "end_ns": end * NANOSECONDS,
        }

        messages = []
        for row in self.conn.execute(query, params):
            (rowid, date, is_from_me, text, body, handle, chat_id, identifier,
             display_name, style, assoc_type, assoc_emoji, guid,
             assoc_guid) = row
            text, from_body = message_text(text, body)
            messages.append(Message(
                rowid=rowid,
                date=apple_to_local(date),
                is_from_me=bool(is_from_me),
                text=text,
                handle_id=handle,
                chat_id=chat_id,
                chat_identifier=identifier,
                chat_display_name=display_name,
                is_group=style == GROUP_CHAT_STYLE,
                associated_message_type=assoc_type or 0,
                associated_message_emoji=assoc_emoji,
                from_attributed_body=from_body,
                guid=guid,
                associated_message_guid=assoc_guid,
                chat_participants=participants.get(chat_id, ()),
            ))
        return messages


@contextlib.contextmanager
def sqlite_copy(source):
    """Copy a database (plus -wal and -shm) to a temp dir and open the copy.

    The original is only ever read as a plain file, never opened with sqlite.
    Yields (connection, path of the copy); both are cleaned up on exit.
    """
    with tempfile.TemporaryDirectory(prefix="imw-") as directory:
        target = os.path.join(directory, os.path.basename(source))
        shutil.copyfile(source, target)
        for suffix in ("-wal", "-shm"):
            # Either file may be absent, or vanish while the app is running.
            with contextlib.suppress(FileNotFoundError):
                shutil.copyfile(source + suffix, target + suffix)
        conn = sqlite3.connect(target)
        try:
            # The default decoder quotes the offending text in its error.
            conn.text_factory = lambda raw: raw.decode("utf-8", "replace")
            yield conn, target
        finally:
            conn.close()


@contextlib.contextmanager
def open_copy(source):
    """Open a temporary copy of a Messages database."""
    with sqlite_copy(source) as (conn, target):
        yield MessagesDB(conn, target)
