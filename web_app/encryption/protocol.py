"""Length-prefixed JSON frames exchanged with the key-holder over its Unix socket."""

from __future__ import annotations

import json
import struct
from typing import Any, BinaryIO

from web_app.config import ConfigManager

_HEADER = struct.Struct(">I")


class ProtocolError(Exception):
    pass


def write_frame(stream: BinaryIO, message: dict[str, Any]) -> None:
    body = json.dumps(message).encode()
    stream.write(_HEADER.pack(len(body)) + body)
    stream.flush()


def read_frame(stream: BinaryIO) -> dict[str, Any] | None:
    """Return the next message, or None if the peer closed before sending one."""
    header = stream.read(_HEADER.size)
    if not header:
        return None
    if len(header) != _HEADER.size:
        raise ProtocolError("truncated frame header")
    (length,) = _HEADER.unpack(header)
    if length > ConfigManager().encryption.max_frame_bytes:
        raise ProtocolError("frame too large")
    body = stream.read(length)
    if len(body) != length:
        raise ProtocolError("truncated frame body")
    message = json.loads(body)
    if not isinstance(message, dict):
        raise ProtocolError("frame is not an object")
    return message
