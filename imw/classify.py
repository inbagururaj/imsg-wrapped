"""Classify 1-on-1 handles as automated senders, contacts, or unsaved people."""
import re

AUTOMATED = "automated"
CONTACT = "contact"
UNSAVED = "unsaved"

SHORT_CODE_DIGITS = range(3, 7)
_PHONE_LIKE = re.compile(r"\+?[0-9\s().-]+")
_NO_REPLY_PHRASES = ("noreply", "donotreply", "notification")
_NO_REPLY_WORDS = {"alert", "alerts", "notify"}


def normalize_handle(handle):
    """Strip a handle and lowercase emails; None if nothing is left."""
    handle = (handle or "").strip()
    if "@" in handle:
        handle = handle.lower()
    return handle or None


def counterpart(message):
    """The other party's handle in a 1-on-1 chat, or None if unknown.

    Sent messages often carry no handle of their own, so the chat is asked
    first.
    """
    if len(message.chat_participants) == 1:
        handle = message.chat_participants[0]
    else:
        handle = message.chat_identifier or message.handle_id
    return normalize_handle(handle)


def is_short_code(handle):
    if not _PHONE_LIKE.fullmatch(handle):
        return False
    return sum(c.isdigit() for c in handle) in SHORT_CODE_DIGITS


def is_sender_id(handle):
    """An alphanumeric sender ID such as "AB-SHOP", or a business chat."""
    if handle.lower().startswith("urn:biz"):
        return True
    return "@" not in handle and any(c.isalpha() for c in handle)


def is_no_reply_address(handle):
    """True for addresses like no-reply@, alerts@ or x.notifications@."""
    if "@" not in handle:
        return False
    local = handle.split("@", 1)[0].lower()
    words = re.split(r"[._+-]+", local)
    compact = "".join(words)
    return (any(phrase in compact for phrase in _NO_REPLY_PHRASES)
            or compact.endswith("alerts")  # "securityalerts"
            or not _NO_REPLY_WORDS.isdisjoint(words))


def classify(handle, name, replied):
    """Classify one normalized handle.

    name is its contact name or None; replied says whether I sent it a real
    message (not a Tapback) in the loaded period.
    """
    if is_short_code(handle) or is_sender_id(handle):
        return AUTOMATED  # even if saved in Contacts
    if name is not None:
        return CONTACT
    if is_no_reply_address(handle) or not replied:
        return AUTOMATED
    return UNSAVED


def classify_handles(messages, book):
    """{handle: kind} for every 1-on-1 handle. Group chats are not examined."""
    handles = set()
    replied = set()
    for message in messages:
        if message.is_group:
            continue
        handle = counterpart(message)
        if handle is None:
            continue
        handles.add(handle)
        if message.is_from_me and not message.is_tapback:
            replied.add(handle)
    return {handle: classify(handle, book.lookup(handle), handle in replied)
            for handle in handles}
