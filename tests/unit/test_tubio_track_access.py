"""End-to-end tests for who can use Tubio tracks, and what may become one."""

import binascii
import logging
import subprocess
from datetime import timedelta
from io import BytesIO
from unittest.mock import patch

import pytest
import requests

from web_app.config import ConfigManager
from web_app.tubio.audio_downloader import AudioDownloader
from web_app.tubio.data_interface import AudioMetadata, DataInterface
from web_app.users import User

JSON = {"Accept": "application/json"}


@pytest.fixture(autouse=True)
def _unlocked(unlocked_keyholder):
    """Tubio metadata is encrypted, so these tests run with the server unlocked."""


@pytest.fixture
def user(auth_loader, client):
    user = auth_loader(User(
        username="listener", password="testpass", folder="test_folder", is_admin=False,
    ))
    with client.session_transaction() as session:
        session["_user_id"] = user.get_id()
    return user


@pytest.fixture
def data():
    return DataInterface()


def _add_track(data: DataInterface, owner: str, crc: int = 101) -> None:
    data.atomic_write(data.audio_file(crc), data=b"original audio")
    data.save_thumbnail(crc, b"thumbnail")
    with data.edit_metadata() as metadata:
        metadata.audios[crc] = AudioMetadata(
            crc=crc, title="Private title", yt_video_id="dQw4w9WgXcQ", is_cached=True,
        )
        metadata.get_user(owner).add_to_playlist(crc, "Road Trip")


def _upload(client, audio: bytes, name: str = "song.m4a", title: str = ""):
    return client.post("/tubio/upload", data={
        "audio_file": (BytesIO(audio), name), "audio_title": title,
    }, content_type="multipart/form-data", follow_redirects=True)


def test_another_users_track_cannot_be_used_or_changed(client, user, data):
    _add_track(data, "someone-else")
    before = data.get_metadata()

    with patch.object(AudioDownloader, "_download_to_temp") as download:
        assert client.get("/tubio/audio/101").status_code == 404
        assert client.get("/tubio/thumbnail/101").status_code == 404
        saved = client.get("/tubio/audio/101/download")
        assert saved.status_code == 302 and "Content-Disposition" not in saved.headers
        assert client.post("/tubio/resync/101", headers=JSON).status_code == 404

    download.assert_not_called()
    assert data.audio_file(101).read_bytes() == b"original audio"
    assert data.get_metadata() == before


def test_resync_keeps_the_old_audio_until_the_new_one_is_ready(client, user, data, tmp_path):
    _add_track(data, user.id)
    playlists = data.get_metadata().users[user.id].playlists
    assert client.get("/tubio/audio/101").data == b"original audio"
    assert client.get("/tubio/thumbnail/101").data == b"thumbnail"

    with patch.object(AudioDownloader, "_download_to_temp", side_effect=RuntimeError("offline")):
        assert client.post("/tubio/resync/101", headers=JSON).status_code == 500
    assert client.get("/tubio/audio/101").data == b"original audio"

    converted = tmp_path / "converted.m4a"
    converted.write_bytes(b"new audio")
    with (
        patch.object(AudioDownloader, "_download_to_temp", return_value=converted),
        patch.object(AudioDownloader, "download_thumbnail"),
    ):
        assert client.post("/tubio/resync/101", headers=JSON).status_code == 200
    assert client.get("/tubio/audio/101").data == b"new audio"
    assert data.get_metadata().users[user.id].playlists == playlists


def test_missing_audio_is_fetched_again_and_a_failed_fetch_keeps_a_good_file(
    client, user, data, tmp_path
):
    _add_track(data, user.id)
    data.audio_file(101).unlink()

    def another_request_finishes_first(*_args):
        data.atomic_write(data.audio_file(101), data=b"good audio")
        raise RuntimeError("HTTP Error 403")

    with patch.object(
        AudioDownloader, "_download_to_temp", side_effect=another_request_finishes_first,
    ):
        assert client.get("/tubio/audio/101").status_code == 500
    assert client.get("/tubio/audio/101").data == b"good audio"

    data.audio_file(101).unlink()
    converted = tmp_path / "converted.m4a"
    converted.write_bytes(b"fetched audio")
    with (
        patch.object(AudioDownloader, "_download_to_temp", return_value=converted),
        patch.object(AudioDownloader, "download_thumbnail"),
    ):
        assert client.get("/tubio/audio/101").data == b"fetched audio"


@pytest.mark.parametrize("video_id, info", [
    ("&list=PLrAXtmErZgOeiKm4sgNOknGvNjby9efdf", None),
    ("dQw4w9WgXcQ", {"id": "dQw4w9WgXcQ", "is_live": True}),
    ("dQw4w9WgXcQ", {"id": "dQw4w9WgXcQ", "duration": 3601}),
])
def test_download_refuses_playlists_live_and_overlong_videos(client, user, data, video_id, info):
    def download(_video_id, options):
        assert options["match_filter"]({"id": "ok", "duration": 3600}, incomplete=False) is None
        # yt-dlp reports a filtered video as a success without writing a file.
        assert options["match_filter"](info, incomplete=False) is not None

    with patch.object(AudioDownloader, "download_audio_file", side_effect=download) as downloader:
        response = client.post("/tubio/youtube_download", headers=JSON, data={
            "video_id": video_id, "title": "Song", "progress_id": "a" * 32,
        })

    assert response.status_code == 400
    assert downloader.called is (info is not None)
    assert data.get_metadata().audios == {}


def test_search_text_and_titles_stay_out_of_logs(client, user, data, caplog):
    caplog.set_level(logging.INFO)
    with data.edit_metadata() as metadata:
        metadata.audios[101] = AudioMetadata(crc=101, title="Private title")
        metadata.get_user(user.id).add_to_playlist(101)

    def rate_limited(url, params=None, **_kwargs):
        response = requests.Response()
        response.status_code = 429
        response.url = requests.Request("GET", url, params=params).prepare().url
        return response

    with patch("web_app.tubio.audio_downloader.requests.get", side_effect=rate_limited):
        query = {"youtube_query": "Private query"}
        assert client.post("/tubio/search", data=query).status_code == 500
        assert client.post("/tubio/suggest", data=query).get_json() == {"suggestions": []}
        assert client.post("/tubio/surprise", data={"seed_crc": "101"}).status_code == 422
        AudioDownloader.download_thumbnail("dQw4w9WgXcQ", 101)

    assert "HTTPError (HTTP status 429)" in caplog.text
    assert "Private" not in caplog.text
    assert "dQw4w9WgXcQ" not in caplog.text


def test_uploads_reuse_the_users_own_track_but_never_another_users(client, user, data):
    audio = b"the same recording"
    crc = binascii.crc32(audio)
    _add_track(data, "someone-else", crc)

    for _ in range(2):
        assert b"Successfully uploaded" in _upload(client, audio, title="Mine").data

    metadata = data.get_metadata()
    [own_crc] = metadata.users[user.id].get_playlist().audio_crcs
    assert own_crc != crc
    assert metadata.audios[own_crc].title == "Mine"
    assert client.get(f"/tubio/audio/{own_crc}").data == audio
    assert data.audio_file(crc).read_bytes() == b"original audio"
    assert client.get(f"/tubio/audio/{crc}").status_code == 404


@pytest.mark.ffmpeg
def test_converted_uploads_are_checked_and_leave_no_files_behind(
    client, user, data, tmp_path, monkeypatch
):
    monkeypatch.setattr(ConfigManager().tubio, "upload_max_duration", timedelta(seconds=3))

    def recording(seconds: int) -> bytes:
        path = tmp_path / f"{seconds}.mp3"
        subprocess.run([
            "ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440",
            "-t", str(seconds), "-metadata", "title=Private title", str(path),
        ], check=True)
        return path.read_bytes()

    assert b"at most" in _upload(client, recording(6), "long.mp3").data
    assert b"could not be read as audio" in _upload(client, b"not audio", "broken.mp3").data
    assert list(data.app_audio_dir.iterdir()) == []

    assert b"Successfully uploaded" in _upload(client, recording(2), "short.mp3").data
    [crc] = data.get_metadata().users[user.id].get_playlist().audio_crcs
    assert list(data.app_audio_dir.iterdir()) == [data.audio_file(crc)]
    served = client.get(f"/tubio/audio/{crc}")
    assert served.data[4:8] == b"ftyp"
    assert b"Private title" not in served.data
