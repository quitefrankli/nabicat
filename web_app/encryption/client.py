"""Thin client for the key-holder. Callers never see the data key."""

from __future__ import annotations

import base64
import socket
from dataclasses import dataclass
from typing import Any

from web_app.config import ConfigManager
from web_app.encryption.errors import (
    EncryptedDataIntegrityError,
    EncryptedDataLocked,
    KeyringMissing,
    WrongPassphrase,
)
from web_app.encryption.protocol import ProtocolError, read_frame, write_frame


@dataclass(frozen=True)
class KeyholderStatus:
    unlocked: bool
    keyring: bool


def status() -> KeyholderStatus:
    """Raises EncryptedDataLocked if the key-holder is not running."""
    response = _request("status")
    return KeyholderStatus(unlocked=response["unlocked"], keyring=response["keyring"])


def require_unlocked() -> None:
    if not status().unlocked:
        raise EncryptedDataLocked()


def unlock(passphrase: str) -> None:
    _request("unlock", passphrase=passphrase)


def lock() -> None:
    _request("lock")


def encrypt(aad: str, plaintext: bytes) -> bytes:
    return _crypt("encrypt", aad, plaintext)


def decrypt(aad: str, sealed: bytes) -> bytes:
    return _crypt("decrypt", aad, sealed)


def _crypt(op: str, aad: str, data: bytes) -> bytes:
    response = _request(op, aad=aad, data=base64.b64encode(data).decode())
    return base64.b64decode(response["data"])


def _request(op: str, **fields: Any) -> dict[str, Any]:
    config = ConfigManager().encryption
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            connection.settimeout(config.client_timeout_s)
            connection.connect(str(config.socket_path))
            with connection.makefile("rwb") as stream:
                write_frame(stream, {"op": op, **fields})
                response = read_frame(stream)
    except (OSError, ProtocolError) as error:
        raise EncryptedDataLocked() from error
    if response is None:
        raise EncryptedDataLocked()
    if response.get("ok"):
        return response
    match response.get("error"):
        case "locked":
            raise EncryptedDataLocked()
        case "integrity":
            raise EncryptedDataIntegrityError(fields["aad"])
        case "wrong_passphrase":
            raise WrongPassphrase()
        case "no_keyring":
            raise KeyringMissing()
    raise RuntimeError(f"key-holder rejected {op}: {response.get('error')}")
