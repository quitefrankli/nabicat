import pytest

from web_app.config import ConfigManager
from web_app.encryption.errors import EncryptedDataLocked
from web_app.maintenance import get_maintenance_jobs
from web_app.metrics.data_interface import DataInterface as MetricsData
from web_app.todoist.data_interface import DataInterface as TodoistData
from web_app.users import User

USER = User("alice", "pw", "alice-folder")


@pytest.fixture
def plaintext_files():
    root = ConfigManager().save_data_path
    goals = root / "todoist" / "alice-folder" / "goals.json"
    metrics = root / "metrics" / "alice-folder" / "data.json"
    for path, body in ((goals, '{"goals": {}}'), (metrics, '{"metrics": {}}')):
        path.parent.mkdir(parents=True)
        path.write_text(body)
    return goals, metrics


def _run(dry_run):
    return get_maintenance_jobs()["encrypt-data"].run(dry_run)


def test_dry_run_reports_without_changing(plaintext_files, keyholder):
    report = _run(dry_run=True)

    assert len(report.details) == 2
    assert [path.read_bytes()[:1] for path in plaintext_files] == [b"{", b"{"]


def test_apply_while_locked_changes_nothing(plaintext_files, keyholder):
    with pytest.raises(EncryptedDataLocked):
        _run(dry_run=False)

    assert [path.read_bytes()[:1] for path in plaintext_files] == [b"{", b"{"]


def test_apply_encrypts_once(plaintext_files, unlocked_keyholder):
    first = _run(dry_run=False)
    second = _run(dry_run=False)

    assert (len(first.details), first.failed) == (2, 0)
    assert (len(second.details), second.failed) == (0, 0)
    assert TodoistData().load_goals(USER).goals == {}
    assert MetricsData().load_data(USER).metrics == {}
