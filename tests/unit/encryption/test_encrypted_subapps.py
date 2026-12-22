"""End-to-end behaviour of the encrypted Todoist, Metrics, Tubio and File Store stores."""

import pytest

from web_app.config import ConfigManager
from web_app.users import User


@pytest.fixture
def user(auth_loader, client):
    user = auth_loader(User("alice", "password", "alice-folder"))
    with client.session_transaction() as session:
        session["_user_id"] = user.get_id()
        session["_fresh"] = True
    return user


def _goals_file():
    return ConfigManager().save_data_path / "todoist" / "alice-folder" / "goals.json"


def _metrics_file():
    return ConfigManager().save_data_path / "metrics" / "alice-folder" / "data.json"


def _tubio_file():
    return ConfigManager().save_data_path / "tubio" / "metadata.json"


def _file_store_file():
    return ConfigManager().save_data_path / "file_store" / "metadata.json"


def test_goals_metrics_playlists_and_file_names_are_stored_encrypted_and_shown(
    client, user, unlocked_keyholder,
):
    from io import BytesIO

    client.post("/todoist/goal/new", data={"name": "Run a marathon", "description": "In spring"})
    client.post("/metrics/new", data={"name": "Resting heart rate", "units": "bpm", "description": ""})
    client.post("/tubio/create_playlist", data={"playlist_name": "Late night jazz"})
    client.post("/file_store/upload", data={"file": (BytesIO(b"hi"), "tax-return-2026.pdf")})

    assert b"Run a marathon" not in _goals_file().read_bytes()
    assert b"Resting heart rate" not in _metrics_file().read_bytes()
    assert b"Late night jazz" not in _tubio_file().read_bytes()
    assert b"tax-return-2026" not in _file_store_file().read_bytes()
    assert "Run a marathon" in client.get("/todoist/").get_data(as_text=True)
    assert "Resting heart rate" in client.get("/metrics/").get_data(as_text=True)
    assert "Late night jazz" in client.get("/tubio/").get_data(as_text=True)
    assert "tax-return-2026.pdf" in client.get("/file_store/").get_data(as_text=True)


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


def test_locked_tubio_shows_locked_page_and_json_error_and_changes_nothing(client, user, keyholder):
    page = client.get("/tubio/", headers=PAGE)
    assert page.status_code == 503
    assert "Encrypted data is locked" in page.get_data(as_text=True)

    response = client.post(
        "/tubio/create_playlist",
        data={"playlist_name": "Mix"},
        headers={"X-Requested-With": "XMLHttpRequest", "Accept": "application/json"},
    )
    assert response.status_code == 503
    assert "locked" in response.get_json()["error"]
    assert not _tubio_file().exists()


def test_account_deletion_is_refused_while_locked(client, user, keyholder, caplog):
    leftover = _goals_file()
    leftover.parent.mkdir(parents=True)
    leftover.write_bytes(b"sealed goals")

    response = client.post("/account/delete", data={"password": "password"})

    assert response.status_code == 302
    assert response.location.endswith("/account/delete")
    assert leftover.exists()
    assert "encrypted_data_locked" in caplog.text


def test_locked_file_store_shows_locked_page_and_json_error_and_changes_nothing(client, user, keyholder):
    from io import BytesIO

    assert client.get("/file_store/", headers=PAGE).status_code == 503
    response = client.post(
        "/file_store/upload",
        data={"file": (BytesIO(b"hi"), "notes.txt")},
        headers={"X-Requested-With": "XMLHttpRequest"},
    )
    assert response.status_code == 503
    assert "locked" in response.get_json()["error"]
    assert not _file_store_file().exists()


def test_unencrypted_features_work_while_locked(client, user, keyholder):
    assert client.get("/api/health").status_code == 200
    client.post("/account/logout")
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


def _stored_anywhere(data: bytes) -> bool:
    return any(
        data in path.read_bytes()
        for path in ConfigManager().save_data_path.rglob("*") if path.is_file()
    )


def _file_store_data():
    from web_app.file_store.data_interface import DataInterface as FileStoreData

    return FileStoreData()


def test_small_upload_never_reaches_disk_in_plaintext(client, user, unlocked_keyholder, monkeypatch):
    from io import BytesIO

    from web_app.encryption import client as encryption_client

    contents = b"private scan of a passport " * 100
    plaintext_seen_before_sealing = []

    def encrypt(label, data):
        if data == contents:  # the whole upload has been read; check nothing hit disk yet
            plaintext_seen_before_sealing.append(_stored_anywhere(contents))
        return seal(label, data)

    seal = encryption_client.encrypt
    monkeypatch.setattr(encryption_client, "encrypt", encrypt)
    client.post("/file_store/upload", data={"file": (BytesIO(contents), "passport.pdf")})

    assert plaintext_seen_before_sealing == [False]
    assert not _stored_anywhere(contents)
    assert _file_store_data().get_file("passport.pdf", user).encrypted
    assert client.get("/file_store/download/passport.pdf").data == contents


def test_file_over_the_limit_is_stored_in_plaintext_and_served(client, user, unlocked_keyholder, monkeypatch):
    from io import BytesIO

    monkeypatch.setattr(ConfigManager().file_store, "encrypted_file_max_bytes", 8)
    contents = b"a long home video"
    client.post("/file_store/upload", data={"file": (BytesIO(contents), "video.mp4")})

    file = _file_store_data().get_file("video.mp4", user)
    assert not file.encrypted
    assert (_file_store_data().files_dir / str(file.blob_id)).read_bytes() == contents
    assert client.get("/file_store/download/video.mp4").data == contents
    partial = client.get("/file_store/preview/video.mp4", headers={"Range": "bytes=2-5"})
    assert (partial.status_code, partial.data) == (206, contents[2:6])


def test_thumbnails_are_stored_sealed_and_unsealed_ones_are_regenerated(
    client, user, unlocked_keyholder, monkeypatch,
):
    from io import BytesIO

    from PIL import Image

    from web_app.encryption.cipher import is_sealed

    # Over the limit, so the thumbnail is the only encrypted copy of the image.
    monkeypatch.setattr(ConfigManager().file_store, "encrypted_file_max_bytes", 8)
    image = BytesIO()
    Image.new("RGB", (400, 200), color="red").save(image, "PNG")
    client.post("/file_store/upload", data={"file": (BytesIO(image.getvalue()), "photo.png")})
    thumbnail = _file_store_data().get_thumbnail_path(_file_store_data().get_file("photo.png", user).blob_id)

    for _ in range(2):  # generated, then read back from disk
        response = client.get("/file_store/thumbnail/photo.png")
        assert response.status_code == 200
        assert Image.open(BytesIO(response.data)).size == (300, 150)
        assert is_sealed(thumbnail.read_bytes())

    thumbnail.write_bytes(response.data)  # as stored before thumbnails were encrypted
    assert client.get("/file_store/thumbnail/photo.png").data[:2] == b"\xff\xd8"
    assert is_sealed(thumbnail.read_bytes())


def test_swapped_file_is_not_served_and_is_logged(client, user, unlocked_keyholder, caplog):
    from io import BytesIO

    client.post("/file_store/upload", data={"file": (BytesIO(b"first secret"), "a.txt")})
    client.post("/file_store/upload", data={"file": (BytesIO(b"second secret"), "b.txt")})
    store = _file_store_data()
    blob = lambda name: store.files_dir / str(store.get_file(name, user).blob_id)  # noqa: E731
    blob("b.txt").write_bytes(blob("a.txt").read_bytes())

    response = client.get("/file_store/download/b.txt")

    assert response.status_code == 500
    assert b"secret" not in response.data
    assert "encryption.integrity_failed" in caplog.text
