from io import BytesIO

import pytest
from PIL import Image

from web_app.config import ConfigManager
from web_app.encryption.cipher import MAGIC, is_sealed
from web_app.encryption.errors import EncryptedDataLocked
from web_app.file_store.data_interface import (
    DataInterface as FileStoreData,
    FileMetadata,
    Metadata,
    UserFileEntry,
    UserMetadata,
)
from web_app.maintenance import get_maintenance_jobs
from web_app.metrics.data_interface import DataInterface as MetricsData
from web_app.todoist.data_interface import DataInterface as TodoistData
from web_app.users import User

USER = User("alice", "pw", "alice-folder")
LIMIT = 64
# File Store contents from before they were encrypted. The second small file
# starts with the sealed format's magic bytes but is plaintext.
SMALL, MAGIC_LOOKALIKE, LARGE = b"small private note", MAGIC + b" plaintext", b"x" * (LIMIT + 1)


def _jpeg() -> bytes:
    image = BytesIO()
    Image.new("RGB", (4, 4), color="blue").save(image, "JPEG")
    return image.getvalue()


@pytest.fixture
def legacy_data(unlocked_keyholder, monkeypatch):
    """Plaintext data as stored before encryption, plus a hidden non-store file."""
    monkeypatch.setattr(ConfigManager().file_store, "encrypted_file_max_bytes", LIMIT)
    root = ConfigManager().save_data_path
    goals = root / "todoist" / "alice-folder" / "goals.json"
    metrics = root / "metrics" / "alice-folder" / "data.json"
    hidden = root / "todoist" / ".claude" / "settings.local.json"
    for path, body in ((goals, '{"goals": {}}'), (metrics, '{"metrics": {}}'), (hidden, '{"permissions": {}}')):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body)

    store = FileStoreData()
    store.files_dir.mkdir(parents=True)
    store.thumbnails_dir.mkdir(parents=True)
    metadata = Metadata(users={USER.id: UserMetadata(user_id=USER.id)})
    for blob_id, (name, contents) in enumerate((("small.txt", SMALL), ("magic.txt", MAGIC_LOOKALIKE), ("large.bin", LARGE))):
        (store.files_dir / str(blob_id)).write_bytes(contents)
        store.get_thumbnail_path(blob_id).write_bytes(_jpeg())
        metadata.files[blob_id] = FileMetadata(blob_id=blob_id, original_name=name, size=len(contents), upload_date="2026-01-01")
        metadata.users[USER.id].files.append(UserFileEntry(blob_id=blob_id, original_name=name, path=name))
    store._save_metadata(metadata)
    return {"goals": goals, "metrics": metrics, "hidden": hidden, "store": store}


def _run(dry_run):
    return get_maintenance_jobs()["encrypt-data"].run(dry_run)


EXPECTED = [
    "todoist/alice-folder/goals.json",
    "metrics/alice-folder/data.json",
    "file_store/files/0",
    "file_store/files/1",
    "file_store/thumbnails/0.jpg",
    "file_store/thumbnails/1.jpg",
    "file_store/thumbnails/2.jpg",
]


def _stored(store, blob_id) -> bytes:
    return (store.files_dir / str(blob_id)).read_bytes()


def test_dry_run_lists_plaintext_files_without_changing_them(legacy_data):
    report = _run(dry_run=True)

    assert sorted(report.details) == sorted(f"would encrypt {label}" for label in EXPECTED)
    store = legacy_data["store"]
    assert [_stored(store, blob_id) for blob_id in range(3)] == [SMALL, MAGIC_LOOKALIKE, LARGE]
    assert legacy_data["goals"].read_text() == '{"goals": {}}'


def test_job_refuses_to_run_while_locked(legacy_data, keyholder):
    keyholder.lock()
    for dry_run in (True, False):
        with pytest.raises(EncryptedDataLocked):
            _run(dry_run)

    assert legacy_data["goals"].read_text() == '{"goals": {}}'


def test_apply_encrypts_store_data_once_and_everything_still_reads(legacy_data):
    first = _run(dry_run=False)
    second = _run(dry_run=False)

    assert sorted(first.details) == sorted(f"encrypted {label}" for label in EXPECTED)
    assert (first.failed, second.details, second.failed) == (0, [], 0)
    assert TodoistData().load_goals(USER).goals == {}
    assert MetricsData().load_data(USER).metrics == {}
    assert legacy_data["hidden"].read_text() == '{"permissions": {}}'

    store = legacy_data["store"]
    for name, contents in (("small.txt", SMALL), ("magic.txt", MAGIC_LOOKALIKE), ("large.bin", LARGE)):
        file = store.get_file(name, USER)
        assert file.encrypted == (contents != LARGE)
        assert (contents in _stored(store, file.blob_id)) == (contents == LARGE)
        assert store.open_blob(file).read() == contents
        assert is_sealed(store.get_thumbnail_path(file.blob_id).read_bytes())
        assert store.get_thumbnail_for_file(name, USER) == (file.blob_id, _jpeg())


def test_blob_sealed_by_an_interrupted_run_is_flagged_not_sealed_twice(legacy_data):
    from web_app.encryption import client

    store = legacy_data["store"]
    sealed = client.encrypt(store.store_label(store.files_dir / "0"), SMALL)
    (store.files_dir / "0").write_bytes(sealed)  # sealed, but the run stopped before saving the flag

    _run(dry_run=False)

    assert _stored(store, 0) == sealed
    assert store.open_blob(store.get_file("small.txt", USER)).read() == SMALL
