import pytest

from web_app.encryption.cipher import Keyring, open_sealed, seal
from web_app.encryption.errors import EncryptedDataIntegrityError, WrongPassphrase

KEY = bytes(range(32))


def test_sealed_data_round_trips_only_under_its_label():
    sealed = seal(KEY, "todoist/alice/goals.json", b'{"goals": {}}')

    assert b"goals" not in sealed
    assert open_sealed(KEY, "todoist/alice/goals.json", sealed) == b'{"goals": {}}'
    with pytest.raises(EncryptedDataIntegrityError):
        open_sealed(KEY, "todoist/bob/goals.json", sealed)


def test_tampered_or_plaintext_data_is_rejected():
    sealed = bytearray(seal(KEY, "metrics/alice/data.json", b"{}"))
    sealed[-1] ^= 1

    with pytest.raises(EncryptedDataIntegrityError):
        open_sealed(KEY, "metrics/alice/data.json", bytes(sealed))
    with pytest.raises(EncryptedDataIntegrityError):
        open_sealed(KEY, "metrics/alice/data.json", b'{"metrics": {}}')


def test_keyring_unwraps_with_its_passphrase_only():
    keyring = Keyring.create("correct horse battery")
    key = keyring.unwrap("correct horse battery")

    assert len(key) == 32
    with pytest.raises(WrongPassphrase):
        keyring.unwrap("wrong passphrase")


def test_passphrase_change_keeps_the_data_key():
    keyring = Keyring.create("old passphrase here")
    changed = keyring.rewrap("old passphrase here", "new passphrase here")

    assert changed.unwrap("new passphrase here") == keyring.unwrap("old passphrase here")
    with pytest.raises(WrongPassphrase):
        changed.unwrap("old passphrase here")
    with pytest.raises(WrongPassphrase):
        keyring.rewrap("not the passphrase", "anything else")
