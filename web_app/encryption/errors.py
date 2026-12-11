"""Errors raised while reading or writing encrypted data."""


class EncryptedDataLocked(Exception):
    """The key-holder is locked or unreachable, so encrypted data is unavailable."""


class EncryptedDataIntegrityError(Exception):
    """Encrypted data failed authentication or is not in the encrypted format."""

    def __init__(self, aad: str) -> None:
        super().__init__(f"integrity check failed for {aad}")
        self.aad = aad


class WrongPassphrase(Exception):
    """The passphrase does not unwrap the keyring."""


class KeyringMissing(Exception):
    """No keyring has been initialised for this data root."""
