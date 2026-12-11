"""The key-holder: the only process that holds the data key.

It starts locked, unlocks when given the admin's passphrase, and seals or
opens data for the web workers, jobs and CLI over a Unix socket that only the
app user can reach. Run it with ``python -m web_app.encryption.keyholder``.
"""

from __future__ import annotations

import base64
import json
import logging
import socketserver
import threading
from pathlib import Path
from typing import Any

from web_app.config import ConfigManager
from web_app.encryption.cipher import Keyring, open_sealed, seal
from web_app.encryption.errors import EncryptedDataIntegrityError, WrongPassphrase
from web_app.encryption.protocol import ProtocolError, read_frame, write_frame
from web_app.logging_utils import configure_logging, log_event


class Keyholder:
    def __init__(self, keyring_path: Path) -> None:
        self._keyring_path = keyring_path
        self._key: bytes | None = None
        self._key_lock = threading.Lock()

    def handle(self, request: dict[str, Any]) -> dict[str, Any]:
        op = request.get("op")
        if op == "status":
            return _ok(unlocked=self._key is not None, keyring=self._keyring_path.exists())
        if op == "unlock":
            return self._unlock(request.get("passphrase"))
        if op == "lock":
            with self._key_lock:
                self._key = None
            return _ok()
        if op in ("encrypt", "decrypt"):
            return self._crypt(op, request.get("aad"), request.get("data"))
        return _error("bad_request")

    def _unlock(self, passphrase: Any) -> dict[str, Any]:
        if not isinstance(passphrase, str):
            return _error("bad_request")
        if not self._keyring_path.exists():
            return _error("no_keyring")
        keyring = Keyring.model_validate_json(self._keyring_path.read_text(encoding="utf-8"))
        try:
            key = keyring.unwrap(passphrase)
        except WrongPassphrase:
            return _error("wrong_passphrase")
        with self._key_lock:
            self._key = key
        return _ok()

    def _crypt(self, op: str, aad: Any, data: Any) -> dict[str, Any]:
        if not isinstance(aad, str) or not isinstance(data, str):
            return _error("bad_request")
        key = self._key
        if key is None:
            return _error("locked")
        payload = base64.b64decode(data)
        try:
            result = seal(key, aad, payload) if op == "encrypt" else open_sealed(key, aad, payload)
        except EncryptedDataIntegrityError:
            return _error("integrity")
        return _ok(data=base64.b64encode(result).decode())


def _ok(**fields: Any) -> dict[str, Any]:
    return {"ok": True, **fields}


def _error(code: str) -> dict[str, Any]:
    return {"ok": False, "error": code}


class _Handler(socketserver.StreamRequestHandler):
    server: _Server

    def handle(self) -> None:
        try:
            request = read_frame(self.rfile)
        except (ProtocolError, json.JSONDecodeError, UnicodeDecodeError) as error:
            log_event(
                "encryption", "encryption.keyholder_request_rejected", level=logging.WARNING,
                reason="malformed_frame", error_type=type(error).__name__,
            )
            return
        if request is not None:
            write_frame(self.wfile, self.server.keyholder.handle(request))


class _Server(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True

    def __init__(self, socket_path: Path, keyholder: Keyholder) -> None:
        config = ConfigManager().encryption
        socket_path.parent.mkdir(mode=config.socket_dir_mode, parents=True, exist_ok=True)
        socket_path.parent.chmod(config.socket_dir_mode)
        socket_path.unlink(missing_ok=True)  # left behind by a previous run
        self.keyholder = keyholder
        super().__init__(str(socket_path), _Handler)
        socket_path.chmod(config.socket_file_mode)


def start(socket_path: Path, keyring_path: Path) -> _Server:
    """Serve a new, locked key-holder in a background thread (debug server, tests)."""
    server = _Server(socket_path, Keyholder(keyring_path))
    threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.1}, name="keyholder", daemon=True,
    ).start()
    log_event("encryption", "encryption.keyholder_started", socket=str(socket_path), unlocked=False)
    return server


def main() -> None:
    configure_logging(debug=False)
    config = ConfigManager().encryption
    server = _Server(config.socket_path, Keyholder(config.keyring_path))
    log_event("encryption", "encryption.keyholder_started", socket=str(config.socket_path), unlocked=False)
    server.serve_forever()


if __name__ == "__main__":
    main()
