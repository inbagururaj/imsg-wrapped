"""Extract plain text from message rows, including attributedBody blobs."""
from typing import Optional, Tuple

ATTACHMENT_PLACEHOLDER = "￼"


def _clean(text):
    return text.replace(ATTACHMENT_PLACEHOLDER, "") or None


def decode_attributed_body(blob) -> Optional[str]:
    """Return the string stored in a typedstream blob, or None if unreadable."""
    if not isinstance(blob, (bytes, bytearray, memoryview)):
        return None
    data = bytes(blob)

    marker = data.find(b"NSString")
    if marker < 0:
        return None
    plus = data.find(b"+", marker + len(b"NSString"))
    if plus < 0:
        return None

    pos = plus + 1
    if pos >= len(data):
        return None
    first = data[pos]
    pos += 1
    if first < 0x80:
        length = first
    elif first in (0x81, 0x82):
        width = 2 if first == 0x81 else 4
        if pos + width > len(data):
            return None
        length = int.from_bytes(data[pos:pos + width], "little")
        pos += width
    else:
        return None

    if pos + length > len(data):
        return None
    try:
        text = data[pos:pos + length].decode("utf-8")
    except UnicodeDecodeError:
        return None
    return _clean(text)


def message_text(text, attributed_body) -> Tuple[Optional[str], bool]:
    """Return (text, came_from_attributed_body)."""
    if text:
        cleaned = _clean(text)
        if cleaned is not None:
            return cleaned, False
    decoded = decode_attributed_body(attributed_body)
    return decoded, decoded is not None
