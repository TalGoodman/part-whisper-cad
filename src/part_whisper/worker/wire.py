"""Messages between the app and its worker processes.

Every message is a small head (kind and length) and then JSON text or the bytes of a file. Nothing
is pickled, so a message can never carry code.

Owner: geometry.
"""

from __future__ import annotations

import json
import struct
from typing import IO, Any

_HEAD = struct.Struct("<BI")
_JSON, _BYTES = 0, 1
LONGEST_MESSAGE = 1 << 30


def write_message(stream: IO[bytes], message: dict[str, Any] | bytes) -> None:
    if isinstance(message, bytes):
        kind, data = _BYTES, message
    else:
        kind, data = _JSON, json.dumps(message, separators=(",", ":")).encode()
    stream.write(_HEAD.pack(kind, len(data)) + data)
    stream.flush()


def read_message(stream: IO[bytes]) -> dict[str, Any] | bytes | None:
    """The next message, or None when the other side is gone."""
    head = _read(stream, _HEAD.size)
    if head is None:
        return None
    kind, length = _HEAD.unpack(head)
    if kind not in {_JSON, _BYTES} or length > LONGEST_MESSAGE:
        return None
    data = _read(stream, length)
    if data is None or kind == _BYTES:
        return data
    return json.loads(data)


def _read(stream: IO[bytes], length: int) -> bytes | None:
    parts = []
    while length:
        part = stream.read(length)
        if not part:
            return None
        parts.append(part)
        length -= len(part)
    return b"".join(parts)
