"""AES-256-GCM sealing of encrypted-store data and the passphrase-wrapped keyring.

Sealed data is ``MAGIC | nonce | ciphertext+tag``. The associated data is
``MAGIC`` plus a caller-chosen label (a store-relative path or a cache key), so
a sealed value only opens under the label it was sealed for.
"""

from __future__ import annotations

import base64
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id
from pydantic import BaseModel

from web_app.config import ConfigManager
from web_app.encryption.errors import EncryptedDataIntegrityError, WrongPassphrase

MAGIC = b"NCP1"
_KEYRING_LABEL = "keyring"


def is_sealed(data: bytes) -> bool:
    return data.startswith(MAGIC)


def seal(key: bytes, aad: str, plaintext: bytes) -> bytes:
    nonce = os.urandom(ConfigManager().encryption.nonce_bytes)
    return MAGIC + nonce + AESGCM(key).encrypt(nonce, plaintext, MAGIC + aad.encode())


def open_sealed(key: bytes, aad: str, sealed: bytes) -> bytes:
    if not is_sealed(sealed):
        raise EncryptedDataIntegrityError(aad)
    start = len(MAGIC)
    end = start + ConfigManager().encryption.nonce_bytes
    try:
        return AESGCM(key).decrypt(sealed[start:end], sealed[end:], MAGIC + aad.encode())
    except (InvalidTag, ValueError) as error:
        raise EncryptedDataIntegrityError(aad) from error


class Keyring(BaseModel):
    """The data key, wrapped by a key derived from the admin's passphrase."""

    version: int
    salt: str
    memory_kib: int
    iterations: int
    lanes: int
    wrapped_key: str

    @classmethod
    def create(cls, passphrase: str) -> Keyring:
        key = os.urandom(ConfigManager().encryption.key_bytes)
        return cls._wrap(key, passphrase)

    def unwrap(self, passphrase: str) -> bytes:
        kek = _derive(passphrase, base64.b64decode(self.salt),
                      self.memory_kib, self.iterations, self.lanes)
        try:
            return open_sealed(kek, _KEYRING_LABEL, base64.b64decode(self.wrapped_key))
        except EncryptedDataIntegrityError as error:
            raise WrongPassphrase() from error

    def rewrap(self, passphrase: str, new_passphrase: str) -> Keyring:
        """Wrap the same data key under a new passphrase, with current KDF settings."""
        return self._wrap(self.unwrap(passphrase), new_passphrase)

    @classmethod
    def _wrap(cls, key: bytes, passphrase: str) -> Keyring:
        config = ConfigManager().encryption
        salt = os.urandom(config.argon2_salt_bytes)
        kek = _derive(passphrase, salt, config.argon2_memory_kib,
                      config.argon2_iterations, config.argon2_lanes)
        return cls(
            version=config.keyring_version,
            salt=base64.b64encode(salt).decode(),
            memory_kib=config.argon2_memory_kib,
            iterations=config.argon2_iterations,
            lanes=config.argon2_lanes,
            wrapped_key=base64.b64encode(seal(kek, _KEYRING_LABEL, key)).decode(),
        )


def _derive(passphrase: str, salt: bytes, memory_kib: int, iterations: int, lanes: int) -> bytes:
    return Argon2id(
        salt=salt,
        length=ConfigManager().encryption.key_bytes,
        iterations=iterations,
        lanes=lanes,
        memory_cost=memory_kib,
    ).derive(passphrase.encode())
