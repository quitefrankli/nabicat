from pathlib import Path
import shutil
import tempfile

import pytest

from web_app.config import ConfigManager
from web_app.encryption import client, debug_keyholder
from web_app.encryption.cipher import Keyring


@pytest.fixture
def debug_config(monkeypatch):
    # Unix socket paths are length-limited, so keep this one short.
    directory = Path(tempfile.mkdtemp(prefix="kh-", dir="/tmp"))
    config = ConfigManager()
    monkeypatch.setattr(config, "debug_mode", True)
    monkeypatch.setattr(config, "debug_data_root", directory / "data")
    yield config
    shutil.rmtree(directory)


def test_debug_server_starts_unlocked_and_reads_its_data_after_a_restart(debug_config):
    debug_keyholder.start_unlocked()
    sealed = client.encrypt("label", b"goal")

    debug_keyholder.start_unlocked()
    assert client.decrypt("label", sealed) == b"goal"


def test_debug_keyring_with_its_own_passphrase_is_kept_and_stays_locked(debug_config):
    path = debug_config.encryption.keyring_path
    path.parent.mkdir(parents=True)
    original = Keyring.create("my own debug passphrase").model_dump_json()
    path.write_text(original)

    debug_keyholder.start_unlocked()
    assert not client.status().unlocked
    assert path.read_text() == original


def test_debug_passphrase_is_refused_outside_debug_mode():
    with pytest.raises(RuntimeError):
        debug_keyholder.start_unlocked()
    assert not ConfigManager().encryption.keyring_path.exists()
