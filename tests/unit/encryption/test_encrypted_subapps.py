"""End-to-end behaviour of the encrypted Todoist and Metrics stores."""

import pytest

from web_app.config import ConfigManager
from web_app.users import User


@pytest.fixture
def user(auth_loader, client):
    user = auth_loader(User("alice", "password", "alice-folder"))
    with client.session_transaction() as session:
        session["_user_id"] = user.id
        session["_fresh"] = True
    return user


def _goals_file():
    return ConfigManager().save_data_path / "todoist" / "alice-folder" / "goals.json"


def _metrics_file():
    return ConfigManager().save_data_path / "metrics" / "alice-folder" / "data.json"


def test_goals_and_metrics_are_stored_encrypted_and_shown(client, user, unlocked_keyholder):
    client.post("/todoist/goal/new", data={"name": "Run a marathon", "description": "In spring"})
    client.post("/metrics/new", data={"name": "Resting heart rate", "units": "bpm", "description": ""})

    assert b"Run a marathon" not in _goals_file().read_bytes()
    assert b"Resting heart rate" not in _metrics_file().read_bytes()
    assert "Run a marathon" in client.get("/todoist/").get_data(as_text=True)
    assert "Resting heart rate" in client.get("/metrics/").get_data(as_text=True)


def test_backup_holds_keyring_and_encrypted_data_that_restores(client, user, unlocked_keyholder):
    from unittest.mock import patch

    from web_app.data_interface import DataInterface
    from web_app.metrics.data_interface import DataInterface as MetricsData
    from web_app.todoist.data_interface import DataInterface as TodoistData

    client.post("/todoist/goal/new", data={"name": "Learn Italian", "description": ""})
    client.post("/metrics/new", data={"name": "Sleep", "units": "h", "description": ""})
    keyring = ConfigManager().encryption.keyring_path
    keyring.write_bytes(unlocked_keyholder.keyring_path.read_bytes())
    DataInterface().users_file.write_text("[]")

    backup = DataInterface().generate_backup_dir()
    with patch.object(DataInterface, "generate_metadata_file"):
        DataInterface().backup_data(backup)
    TodoistData().backup_data(backup)
    MetricsData().backup_data(backup)

    assert (backup / keyring.name).read_bytes() == keyring.read_bytes()
    backed_up_goals = backup / "todoist" / "alice-folder" / "goals.json"
    assert b"Learn Italian" not in backed_up_goals.read_bytes()
    assert b"Sleep" not in (backup / "metrics" / "alice-folder" / "data.json").read_bytes()

    _goals_file().write_bytes(backed_up_goals.read_bytes())
    goals = TodoistData().load_goals(user).goals.values()
    assert [goal.name for goal in goals] == ["Learn Italian"]


PAGE = {"Accept": "text/html"}


def test_locked_pages_return_503_and_change_nothing(client, user, keyholder):
    page = client.get("/todoist/", headers=PAGE)
    assert page.status_code == 503
    assert "Encrypted data is locked" in page.get_data(as_text=True)
    assert client.get("/metrics/", headers=PAGE).status_code == 503

    assert client.post("/metrics/new", data={"name": "Weight", "units": "kg", "description": ""}).status_code == 503
    assert client.post("/todoist/goal/new", data={"name": "Goal", "description": ""}).status_code == 503
    assert not _metrics_file().exists()
    assert not _goals_file().exists()


def test_unencrypted_features_work_while_locked(client, user, keyholder):
    assert client.get("/tubio/", headers=PAGE).status_code == 200
    assert client.get("/file_store/", headers=PAGE).status_code == 200
    assert client.get("/api/health").status_code == 200
    client.get("/account/logout")
    assert client.get("/account/login", headers=PAGE).status_code == 200


def test_tampered_file_is_rejected_and_logged(client, user, unlocked_keyholder, caplog):
    client.post("/metrics/new", data={"name": "Weight", "units": "kg", "description": ""})
    sealed = _metrics_file().read_bytes()
    _metrics_file().write_bytes(sealed[:-1] + bytes([sealed[-1] ^ 1]))

    assert client.get("/metrics/", headers=PAGE).status_code == 500
    assert "encryption.integrity_failed" in caplog.text


def test_unmigrated_data_reads_as_locked_until_unlocked(client, user, keyholder):
    _goals_file().parent.mkdir(parents=True)
    _goals_file().write_text('{"goals": {}}')

    assert client.get("/todoist/", headers=PAGE).status_code == 503
    assert _goals_file().read_text() == '{"goals": {}}'
