import pytest

from web_app.encryption import client
from web_app.encryption.errors import (
    EncryptedDataIntegrityError,
    EncryptedDataLocked,
    KeyringMissing,
    WrongPassphrase,
)


def test_keyholder_starts_locked_and_refuses_crypto(keyholder):
    assert client.status() == client.KeyholderStatus(unlocked=False, keyring=True)
    with pytest.raises(EncryptedDataLocked):
        client.encrypt("todoist/a/goals.json", b"{}")


def test_unlock_seals_and_lock_takes_effect_immediately(keyholder):
    keyholder.unlock()
    sealed = client.encrypt("todoist/a/goals.json", b'{"goals": {}}')

    assert client.decrypt("todoist/a/goals.json", sealed) == b'{"goals": {}}'
    with pytest.raises(EncryptedDataIntegrityError) as error:
        client.decrypt("todoist/b/goals.json", sealed)
    assert error.value.aad == "todoist/b/goals.json"

    keyholder.lock()
    assert not client.status().unlocked
    with pytest.raises(EncryptedDataLocked):
        client.decrypt("todoist/a/goals.json", sealed)


def test_wrong_passphrase_and_missing_keyring_keep_it_locked(keyholder):
    with pytest.raises(WrongPassphrase):
        client.unlock("not the passphrase")
    assert not client.status().unlocked

    keyholder.keyring_path.unlink()
    with pytest.raises(KeyringMissing):
        client.unlock(keyholder.passphrase)


def test_unreachable_keyholder_reads_as_locked():
    with pytest.raises(EncryptedDataLocked):
        client.status()
