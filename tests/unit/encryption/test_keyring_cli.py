import pytest
from click.testing import CliRunner

from web_app.config import ConfigManager
from web_app.encryption import client
from web_app.encryption.cipher import Keyring
from web_app.encryption.cli import cli
from web_app.encryption.errors import WrongPassphrase

OLD = "first long passphrase"
NEW = "second long passphrase"


@pytest.fixture(autouse=True)
def _no_logging_setup(monkeypatch):
    monkeypatch.setattr("web_app.encryption.cli.configure_logging", lambda debug: None)


def _run(*args, input_lines):
    return CliRunner().invoke(cli, list(args), input="\n".join(input_lines) + "\n")


def _keyring() -> Keyring:
    return Keyring.model_validate_json(ConfigManager().encryption.keyring_path.read_text())


def test_init_creates_keyring_once():
    created = _run("init", input_lines=[OLD, OLD])
    assert created.exit_code == 0, created.output
    original = ConfigManager().encryption.keyring_path.read_bytes()
    assert len(_keyring().unwrap(OLD)) == 32

    again = _run("init", input_lines=[NEW, NEW])
    assert again.exit_code != 0
    assert ConfigManager().encryption.keyring_path.read_bytes() == original


def test_change_passphrase_requires_current_and_keeps_data_key():
    _run("init", input_lines=[OLD, OLD])
    key = _keyring().unwrap(OLD)

    assert _run("change-passphrase", input_lines=["wrong passphrase", NEW, NEW]).exit_code != 0
    changed = _run("change-passphrase", input_lines=[OLD, NEW, NEW])

    assert changed.exit_code == 0, changed.output
    assert _keyring().unwrap(NEW) == key
    with pytest.raises(WrongPassphrase):
        _keyring().unwrap(OLD)


def test_unlock_through_the_keyholder(keyholder):
    assert _run("unlock", input_lines=["not the passphrase"]).exit_code != 0
    assert not client.status().unlocked

    unlocked = _run("unlock", input_lines=[keyholder.passphrase])
    assert unlocked.exit_code == 0, unlocked.output
    assert client.status().unlocked
