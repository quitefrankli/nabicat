"""``keyring``: initialise the keyring, change its passphrase, or unlock the key-holder."""

from __future__ import annotations

import logging

import click

from web_app.config import ConfigManager
from web_app.data_interface import DataInterface
from web_app.encryption import client
from web_app.encryption.cipher import Keyring
from web_app.encryption.errors import EncryptedDataLocked, KeyringMissing, WrongPassphrase
from web_app.logging_utils import configure_logging, log_event


@click.group()
@click.option("--debug", is_flag=True, default=False, help="Use the debug data root and key-holder.")
def cli(debug: bool) -> None:
    ConfigManager().debug_mode = debug
    configure_logging(debug=debug)


@cli.command()
def init() -> None:
    """Create the keyring and choose its passphrase."""
    path = ConfigManager().encryption.keyring_path
    if path.exists():
        _reject("keyring_init", "keyring_exists")
        raise click.ClickException(f"A keyring already exists at {path}; it was not changed.")
    click.echo(
        "Keep an offline copy of this passphrase. Without it, encrypted data and "
        "every backup of it are unrecoverable."
    )
    _write(Keyring.create(_new_passphrase()))
    log_event("encryption", "encryption.keyring_initialised", source="cli")
    click.echo(f"Keyring created at {path}. Unlock the server to use it.")


@cli.command("change-passphrase")
def change_passphrase() -> None:
    """Re-wrap the data key under a new passphrase; data is not re-encrypted."""
    keyring = _load()
    current = click.prompt("Current passphrase", hide_input=True)
    try:
        changed = keyring.rewrap(current, _new_passphrase())
    except WrongPassphrase:
        _reject("passphrase_change", "wrong_passphrase")
        raise click.ClickException("The current passphrase is not correct.") from None
    _write(changed)
    log_event("encryption", "encryption.passphrase_changed", source="cli")
    click.echo("Passphrase changed.")


@cli.command()
def unlock() -> None:
    """Unlock the running key-holder."""
    try:
        client.unlock(click.prompt("Passphrase", hide_input=True))
    except WrongPassphrase:
        _reject("unlock", "wrong_passphrase")
        raise click.ClickException("That passphrase is not correct.") from None
    except KeyringMissing:
        _reject("unlock", "no_keyring")
        raise click.ClickException("No keyring exists yet; run `keyring init` first.") from None
    except EncryptedDataLocked:
        _reject("unlock", "keyholder_unavailable")
        raise click.ClickException("The key-holder is not running.") from None
    log_event("encryption", "encryption.unlocked", source="cli")
    click.echo("Encrypted data is unlocked.")


def _new_passphrase() -> str:
    passphrase = click.prompt("New passphrase", hide_input=True, confirmation_prompt=True)
    minimum = ConfigManager().encryption.min_passphrase_length
    if len(passphrase) < minimum:
        raise click.ClickException(f"Use at least {minimum} characters.")
    return passphrase


def _load() -> Keyring:
    path = ConfigManager().encryption.keyring_path
    if not path.exists():
        raise click.ClickException("No keyring exists yet; run `keyring init` first.")
    return Keyring.model_validate_json(path.read_text(encoding="utf-8"))


def _write(keyring: Keyring) -> None:
    DataInterface().atomic_write(ConfigManager().encryption.keyring_path, keyring.model_dump_json(indent=4))


def _reject(operation: str, reason: str) -> None:
    log_event(
        "encryption", f"encryption.{operation}_rejected", level=logging.WARNING,
        reason=reason, source="cli",
    )
