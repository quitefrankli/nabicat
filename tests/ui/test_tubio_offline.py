"""End-to-end browser coverage for saving Tubio tracks and playing them offline."""

import binascii
from contextlib import contextmanager
from pathlib import Path

import pytest

pytest.importorskip("playwright")
from playwright.sync_api import expect

FIXTURES = Path(__file__).parent / "fixtures"
FIRST, SECOND = FIXTURES / "tone_440.m4a", FIXTURES / "tone_660.m4a"


def _crc(path: Path) -> int:
    return binascii.crc32(path.read_bytes())


def _upload(page, path: Path):
    page.evaluate(
        """async ([name, bytes]) => {
            const body = new FormData();
            body.append('audio_file', new File([new Uint8Array(bytes)], name));
            const response = await fetch('/tubio/upload', {method: 'POST', body});
            if (!response.ok) throw new Error(`upload failed: ${response.status}`);
        }""",
        [path.name, list(path.read_bytes())],
    )


@contextmanager
def _offline(page, data_root: Path):
    """Go offline with no audio reachable from the server, HTTP cache or media
    buffer, so playback can only come from tracks saved on the device.

    The reload drops Chromium's in-memory media buffer, and browser offline
    emulation does not reach service-worker fetches, so the server's audio
    files are moved aside as well.
    """
    page.reload()
    _wait_offline_ready(page)
    page.context.new_cdp_session(page).send("Network.clearBrowserCache")
    page.context.set_offline(True)
    moved = [
        (audio, audio.with_suffix(".offline-test"))
        for path in (FIRST, SECOND)
        for audio in data_root.rglob(f"{_crc(path)}.m4a")
    ]
    for audio, aside in moved:
        audio.rename(aside)
    try:
        yield
    finally:
        for audio, aside in moved:
            aside.rename(audio)
        page.context.set_offline(False)


def _wait_offline_ready(page):
    page.wait_for_function(
        "() => Boolean(navigator.serviceWorker.controller)"
        " && document.body.classList.contains('tubio-offline-supported')"
    )


@pytest.fixture
def data_root(test_server_instance):
    return test_server_instance.data_root


@pytest.fixture
def tubio(browser, test_server):
    """A fresh browser context on Tubio with both fixture tracks in the library."""
    context = browser.new_context()
    page = context.new_page()
    page.goto(test_server)
    for path in (FIRST, SECOND):
        _upload(page, path)
    page.goto(f"{test_server}/tubio")
    _wait_offline_ready(page)
    page.evaluate("() => window.cacheManager.clearSavedAudio()")
    page.evaluate("() => Tubio.offline.refresh()")
    yield page
    context.close()


def _play(page, path: Path):
    page.evaluate(
        "crc => Tubio.player.handleAction('toggle-track', "
        "document.querySelector(`.playlist-track[data-playlist-kind=\"regular\"]"
        "[data-audio-crc=\"${crc}\"]`))",
        _crc(path),
    )


def _wait_playing(page, path: Path):
    page.wait_for_function(
        """crc => {
            const audio = document.getElementById('tubio-audio');
            return audio.dataset.crc === String(crc) && !audio.paused
                && audio.currentTime > 0;
        }""",
        arg=_crc(path),
    )


def _pause(page):
    page.evaluate("() => Tubio.player.handleAction('toggle-playback')")


def _save(page, path: Path):
    _play(page, path)
    page.wait_for_function(
        "crc => document.querySelector(`.playlist-track[data-audio-crc=\"${crc}\"]`)"
        ".classList.contains('track-offline')",
        arg=_crc(path),
    )
    _pause(page)


def _saved_paths(page):
    return page.evaluate("async () => (await window.cacheManager.savedAudio()).paths")


def test_played_track_is_saved_and_plays_and_seeks_offline(tubio, data_root):
    _save(tubio, FIRST)
    assert _saved_paths(tubio) == [f"/tubio/audio/{_crc(FIRST)}"]
    assert not tubio.locator("#tubio-offline-usage").text_content().startswith("0.0 B")

    with _offline(tubio, data_root):
        _play(tubio, FIRST)
        _wait_playing(tubio, FIRST)
        tubio.evaluate("() => { document.getElementById('tubio-audio').currentTime = 8; }")
        tubio.wait_for_function(
            "() => { const a = document.getElementById('tubio-audio');"
            " return a.currentTime > 8.3 && !a.error; }"
        )

    tubio.evaluate("() => document.getElementById('clear-offline-confirm').click()")
    tubio.wait_for_function(
        "() => !document.querySelector('.playlist-track.track-offline')"
    )
    assert _saved_paths(tubio) == []
    assert tubio.locator("#tubio-offline-usage").text_content().startswith("0.0 B")


def test_offline_queue_skips_unsaved_tracks(tubio, data_root):
    _save(tubio, FIRST)
    with _offline(tubio, data_root):
        tubio.evaluate("() => Tubio.player.handleAction('cycle-loop')")  # loop playlist
        _play(tubio, SECOND)
        _wait_playing(tubio, FIRST)
        expect(
            tubio.locator(".tubio-notification", has_text="Skipped 1 track")
        ).to_have_count(1)


def test_full_budget_streams_without_saving(tubio):
    tubio.evaluate("() => { window.cacheManager.MAX_CACHE_SIZE = 1; }")
    _play(tubio, FIRST)
    _wait_playing(tubio, FIRST)
    expect(tubio.locator(".tubio-notification", has_text="Offline storage is full")).to_have_count(1)
    assert _saved_paths(tubio) == []


def test_deleting_a_track_removes_its_saved_copy(tubio):
    _save(tubio, SECOND)
    tubio.on("dialog", lambda dialog: dialog.accept())
    tubio.evaluate(
        "crc => document.querySelector(`.playlist-track[data-playlist-kind=\"regular\"]"
        "[data-audio-crc=\"${crc}\"] [data-tubio-action=\"remove-track\"]`).click()",
        _crc(SECOND),
    )
    tubio.wait_for_function(
        "async () => (await window.cacheManager.savedAudio()).paths.length === 0"
    )


def test_streams_without_offline_ui_when_service_workers_are_unavailable(
    browser, test_server
):
    context = browser.new_context()
    context.add_init_script(
        "delete Navigator.prototype.serviceWorker;"
    )
    page = context.new_page()
    page.goto(test_server)
    _upload(page, FIRST)
    page.goto(f"{test_server}/tubio")
    page.wait_for_load_state("networkidle")
    _play(page, FIRST)
    _wait_playing(page, FIRST)
    assert not page.evaluate("() => document.body.classList.contains('tubio-offline-supported')")
    expect(page.locator(".sidebar-offline")).to_be_hidden()
    context.close()
