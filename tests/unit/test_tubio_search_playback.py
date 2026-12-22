"""End-to-end tests for playing Tubio search results without keeping them."""

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from bs4 import BeautifulSoup

from web_app.config import ConfigManager
from web_app.tubio.audio_downloader import AudioDownloader
from web_app.tubio.data_interface import AudioMetadata, DataInterface, Playlist
from web_app.users import User


@pytest.fixture(autouse=True)
def _unlocked(unlocked_keyholder):
    """Tubio metadata is encrypted, so these tests run with the server unlocked."""


@pytest.fixture
def user(auth_loader, client):
    user = auth_loader(User(
        username="search-user",
        password="testpass",
        folder="test_folder",
        is_admin=False,
    ))
    with client.session_transaction() as session:
        session["_user_id"] = user.get_id()
    return user


@pytest.fixture
def data():
    return DataInterface()


@pytest.fixture
def fake_download(tmp_path):
    """Make on-demand conversion write fake audio instead of calling YouTube."""
    def download_to_temp(_data, video_id, _max_duration, _progress=None):
        converted = tmp_path / f"converted-{video_id}.m4a"
        converted.write_bytes(f"audio-{video_id}".encode())
        return converted

    with (
        patch.object(AudioDownloader, "_download_to_temp", side_effect=download_to_temp),
        patch.object(AudioDownloader, "download_thumbnail"),
    ):
        yield


def _search_key() -> str:
    return ConfigManager().tubio.search_playlist_storage_key


def _play(client, video_id: str, title: str):
    return client.post(
        "/tubio/search/play",
        data={"video_id": video_id, "title": title},
        headers={"Accept": "application/json"},
    )


def _post(client, url: str):
    return client.post(url, headers={"Accept": "application/json"})


def _panel(data: DataInterface, user: User) -> Playlist | None:
    return data.get_metadata().get_user(user.id).get_temporary_playlist(_search_key())


def test_search_result_plays_without_joining_library_and_expires(
    client, user, data, fake_download
):
    first = _play(client, "songAAAAAAA", "Song A")
    assert first.status_code == 200
    crc_a = first.get_json()["crc"]
    assert "Song A" in first.get_json()["playlist"]["html"]

    cached = _post(client, f"/tubio/audio/{crc_a}/cache")
    assert cached.get_json()["is_cached"] is True
    audio_a = data.get_audio_path(crc_a)
    assert audio_a.read_bytes() == b"audio-songAAAAAAA"
    served = client.get(f"/tubio/audio/{crc_a}")
    assert served.status_code == 200

    crc_b = _play(client, "songBBBBBBB", "Song B").get_json()["crc"]
    replay = _play(client, "songAAAAAAA", "Song A")
    assert replay.get_json()["playlist"]["audio_crcs"] == [crc_a, crc_b]

    user_metadata = data.get_metadata().get_user(user.id)
    assert all(not playlist.audio_crcs for playlist in user_metadata.get_playlists())

    page = BeautifulSoup(client.get("/tubio/").data, "html.parser")
    assert "Song A" in page.select_one("#search-played").get_text()
    assert "Played from search" not in page.select_one("#playlists").get_text()

    favourited = _post(client, f"/tubio/search/tracks/{crc_b}/favourite")
    assert favourited.status_code == 200
    assert "Favourited" in favourited.get_json()["playlist"]["html"]
    assert "Song B" in favourited.get_json()["library_html"]
    favourites = data.get_metadata().get_user(user.id).get_playlist()
    assert favourites.audio_crcs == [crc_b]

    data.cleanup_unused_resources(
        now=datetime.now(timezone.utc) + timedelta(hours=2),
    )
    assert _panel(data, user) is None
    metadata = data.get_metadata()
    assert crc_a not in metadata.audios
    assert not audio_a.exists()
    assert crc_b in metadata.audios
    assert metadata.get_user(user.id).get_playlist().audio_crcs == [crc_b]
    page = BeautifulSoup(client.get("/tubio/").data, "html.parser")
    assert page.select_one("#search-played").get_text(strip=True) == ""


def test_full_panel_drops_the_least_recently_played_song(
    client, user, data, monkeypatch
):
    monkeypatch.setattr(ConfigManager().tubio, "search_playlist_max_tracks", 2)
    crcs = [
        _play(client, f"song{index}AAAAAA", f"Song {index}").get_json()["crc"]
        for index in range(3)
    ]

    assert _panel(data, user).audio_crcs == [crcs[2], crcs[1]]
    assert crcs[0] not in data.get_metadata().audios


def test_search_play_rejects_invalid_results(client, user, data):
    assert _play(client, "not a video id", "Song").status_code == 400
    assert _play(client, "songAAAAAAA", "").status_code == 400
    assert _panel(data, user) is None


def test_panel_songs_are_private_and_expire(client, user, data):
    now = datetime.now(timezone.utc)
    with data.edit_metadata() as metadata:
        for crc, video_id in ((101, "otheruser01"), (202, "expiredsong")):
            metadata.audios[crc] = AudioMetadata(
                crc=crc, title="Song", yt_video_id=video_id,
            )
        metadata.get_user("someone-else").set_temporary_playlist(
            _search_key(),
            Playlist(name="Played from search", audio_crcs=[101], last_active=now),
        )
        metadata.get_user(user.id).set_temporary_playlist(
            _search_key(),
            Playlist(
                name="Played from search",
                audio_crcs=[202],
                last_active=now - timedelta(hours=2),
            ),
        )

    for crc in (101, 202):
        assert _post(client, f"/tubio/audio/{crc}/cache").status_code == 404
        assert _post(client, f"/tubio/search/tracks/{crc}/favourite").status_code == 404
    assert data.get_metadata().get_user(user.id).get_playlist().audio_crcs == []


@patch("web_app.tubio.routes.surprise.AudioDownloader.get_mix_related")
def test_suggest_more_seeds_discover_from_a_panel_song(related, client, user):
    related.return_value = [
        {"video_id": "suggested01", "title": "Suggested", "duration_s": 120},
    ]
    crc = _play(client, "songAAAAAAA", "Song A").get_json()["crc"]

    response = client.post(
        "/tubio/surprise",
        data={"seed_crc": str(crc)},
        headers={"Accept": "application/json"},
    )

    assert response.status_code == 200
    related.assert_called_once_with("songAAAAAAA")
    assert "Suggested" in response.get_json()["playlist"]["html"]
