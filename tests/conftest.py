"""Shared isolated application fixtures for pytest."""

import shutil
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest

KEYHOLDER_PASSPHRASE = "test passphrase for the keyholder"


@pytest.fixture(autouse=True)
def _isolated_runtime(monkeypatch, tmp_path):
    """Give each test fresh Redis and keep configured data outside user data."""
    import fakeredis
    import web_app.redis_client as redis_client
    from web_app.auth import limiter
    from web_app.config import ConfigManager

    monkeypatch.setattr(redis_client, "_client", fakeredis.FakeRedis())
    monkeypatch.setattr(limiter, "enabled", False)
    monkeypatch.setattr(ConfigManager, "_instance", None)
    config = ConfigManager()
    monkeypatch.setattr(config, "debug_mode", False)
    monkeypatch.setattr(config, "production_data_root", tmp_path / "production")
    monkeypatch.setattr(config, "debug_data_root", tmp_path / "debug")
    # Cheap key derivation; no test may reach a real key-holder socket.
    monkeypatch.setattr(config.encryption, "argon2_memory_kib", 1024)
    monkeypatch.setattr(config.encryption, "argon2_iterations", 1)
    monkeypatch.setattr(config.encryption, "argon2_lanes", 1)
    monkeypatch.setattr(
        config.encryption, "production_socket_path", tmp_path / "unused" / "keyholder.sock",
    )


@pytest.fixture
def app(_isolated_runtime):
    """Build a fresh Flask app with all blueprints registered."""
    from web_app.app import create_app

    return create_app({
        "TESTING": True,
        "DEBUG": True,
        "SECRET_KEY": "test-secret-key",
        "SESSION_COOKIE_SECURE": False,
        "WTF_CSRF_ENABLED": False,
        "RATELIMIT_ENABLED": False,
    })


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def runner(app):
    return app.test_cli_runner()


@pytest.fixture
def auth_loader(monkeypatch):
    """Temporarily configure Flask-Login's loader for a chosen test user."""
    from web_app.auth import login_manager

    def set_user(user):
        monkeypatch.setattr(
            login_manager,
            "_user_callback",
            lambda user_id: user if user_id == user.get_id() else None,
        )
        return user

    return set_user


@pytest.fixture
def keyholder(monkeypatch):
    """Run a real, locked key-holder in-process with its own keyring."""
    from web_app.config import EncryptionConfig
    from web_app.encryption import client, keyholder as keyholder_service
    from web_app.encryption.cipher import Keyring

    # Unix socket paths are length-limited, so keep this one short.
    directory = Path(tempfile.mkdtemp(prefix="kh-", dir="/tmp"))
    socket_path = directory / "s"
    keyring_path = directory / "keyring.json"
    keyring_path.write_text(Keyring.create(KEYHOLDER_PASSPHRASE).model_dump_json())
    monkeypatch.setattr(EncryptionConfig, "socket_path", property(lambda self: socket_path))
    server = keyholder_service.start(socket_path, keyring_path)
    yield SimpleNamespace(
        passphrase=KEYHOLDER_PASSPHRASE,
        keyring_path=keyring_path,
        unlock=lambda: client.unlock(KEYHOLDER_PASSPHRASE),
        lock=client.lock,
    )
    server.shutdown()
    server.server_close()
    shutil.rmtree(directory)


@pytest.fixture
def unlocked_keyholder(keyholder):
    keyholder.unlock()
    return keyholder
