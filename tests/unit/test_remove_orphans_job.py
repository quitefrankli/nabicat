"""The remove-orphans maintenance job end-to-end through the maintenance API."""

import io
import os
import time

from werkzeug.datastructures import FileStorage

from web_app.api_auth import issue_api_token
from web_app.config import ConfigManager
from web_app.data_interface import DataInterface
from web_app.file_store.data_interface import DataInterface as FileStoreDataInterface
from web_app.tubio.data_interface import AudioMetadata, DataInterface as TubioDataInterface
from web_app.users import User


def _make_old(path) -> None:
    old = time.time() - 2 * ConfigManager().orphan_min_age_s
    os.utime(path, (old, old))


def test_remove_orphans_dry_runs_applies_and_skips_locked_stores(client, keyholder):
    with DataInterface().edit_users() as users:
        users.root = [User.create(username="admin", password="pass", folder="admin", is_admin=True)]
    with client.application.app_context():
        token = issue_api_token(DataInterface().load_users()["admin"])

    def run(**payload):
        response = client.post("/api/maintenance", json={"job": "remove-orphans", **payload},
                               headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 200
        return response.get_json()

    keyholder.unlock()
    file_store, tubio = FileStoreDataInterface(), TubioDataInterface()
    blob_id = file_store.save_file(FileStorage(io.BytesIO(b"notes"), "notes.txt"), User("admin", folder="admin"))
    with tubio.edit_metadata() as metadata:
        metadata.audios[101] = AudioMetadata(crc=101, title="Kept")
    orphans = [file_store.thumbnails_dir / "404.jpg", tubio.app_audio_dir / "909.m4a"]
    kept = [file_store.files_dir / str(blob_id), tubio.app_audio_dir / "101.m4a"]
    for path in [*orphans, kept[1]]:
        file_store.atomic_write(path, data=b"leftover")
    for path in [*orphans, *kept]:
        _make_old(path)

    keyholder.lock()
    locked = run(dry_run=False)
    assert locked["summary"] == "tubio: skipped (locked); file_store: skipped (locked)"
    assert locked["failed"] == 2
    assert all(path.exists() for path in orphans)

    keyholder.unlock()
    dry = run()
    assert dry["dry_run"] is True
    assert dry["details"] == [
        "tubio/audio/909.m4a: would remove (8 bytes)",
        "file_store/thumbnails/404.jpg: would remove (8 bytes)",
    ]
    assert all(path.exists() for path in orphans)

    applied = run(dry_run=False)
    assert applied["failed"] == 0
    assert not any(path.exists() for path in orphans)
    assert all(path.exists() for path in kept)
    assert run(dry_run=False)["details"] == []
