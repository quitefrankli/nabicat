"""The debug server's in-process key-holder, which needs no passphrase prompt."""

from __future__ import annotations

import logging

from web_app.config import ConfigManager
from web_app.data_interface import DataInterface
from web_app.encryption import client, keyholder
from web_app.encryption.cipher import Keyring
from web_app.encryption.errors import WrongPassphrase
from web_app.logging_utils import log_event


def start_unlocked() -> None:
    """Serve the debug key-holder, unlocked with the fixed debug passphrase.

    A debug keyring with a passphrase of its own is kept, and stays locked
    until an admin unlocks it.
    """
    config = ConfigManager()
    if not config.debug_mode:
        raise RuntimeError("the debug passphrase must never protect production data")
    encryption = config.encryption
    if not encryption.keyring_path.exists():
        keyring = Keyring.create(encryption.debug_passphrase)
        DataInterface().atomic_write(encryption.keyring_path, keyring.model_dump_json(indent=4))
        log_event("encryption", "encryption.keyring_initialised", source="debug_server")
    keyholder.start(encryption.socket_path, encryption.keyring_path)
    try:
        client.unlock(encryption.debug_passphrase)
    except WrongPassphrase:
        log_event(
            "encryption", "encryption.unlock_rejected", level=logging.WARNING,
            reason="wrong_passphrase", source="debug_server",
        )
    else:
        log_event("encryption", "encryption.unlocked", source="debug_server")
