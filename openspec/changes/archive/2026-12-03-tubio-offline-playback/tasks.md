# Tasks

## 1. Service worker: save, ranged serving, budget

- [x] 1.1 Add `cache_offline_audio_path_prefixes` (substituted into the worker), moving audio out of the public-media prefixes, plus `cache_service_worker_save_timeout_ms`, and bump `cache_service_worker_version` in `config.py`. Verify, by extending the service-worker assertion in `tests/unit/test_deployment.py`, that `/service-worker.js` has no unreplaced placeholders and includes the audio prefix.
- [x] 1.2 Replace the body-reading `getCacheSize` with a sum over `Content-Length` (falling back to blob size). Verify in the UI test from 1.4 that the reported usage equals the cached file's byte size.
- [x] 1.3 Add a serialized `saveAudio` message: skip if already cached; refuse with `reason: "budget"` when usage + `Content-Length` would exceed the smaller of the budget sent with the message and the `storage.estimate()` headroom; otherwise do a full fetch and `cache.put`. Reply `{saved, reason}`. Verify in 1.4, including the budget refusal (page budget set to 1 byte).
- [x] 1.4 Serve `Range` requests to public-media audio from the cache with correct `206`, `Content-Range` and `Content-Length`, and pass cache misses through to the network uncached. Verify with a Playwright test in `tests/ui/test_tubio_offline.py`:
  - play a track and wait for it to be saved;
  - set the browser context offline;
  - play the track and seek mid-track;
  - assert that `currentTime` advances and no media error occurs.

## 2. CacheManager and player integration

- [x] 2.1 Add `saveAudio(url)`, `savedAudio()` and `clearSavedAudio()` to `CacheManager`, and request `navigator.storage.persist()` once after the first successful save. Verify through the 1.4 test that the save reply reaches the page.
- [x] 2.2 In `player.js`, call `saveAudio` when a track starts playing online, and refresh the saved-track markers when the save completes. Verify that the 1.4 test asserts the row gets the offline-available marker without a reload.
- [x] 2.3 Implement offline queue skipping with the check in `requestPlayback`, covering the queue, single tracks and the surprise playlist. Show one toast for skipped tracks and a "nothing available offline" message when no queue entry is saved. Verify with a UI test: with one saved and one unsaved track, going offline skips to the saved track and shows the message.
- [x] 2.4 In `script.js`, remove the saved copy after a successful resync or delete, then refresh the markers. Verify with a UI test that deleting a saved track removes it from `caches` (resync shares the code path).
- [x] 2.5 Hide all offline UI and skip all save calls when `cacheManager.isAvailable()` is false. Verify by checking in a UI test that the offline controls aren't rendered when `navigator.serviceWorker` is removed via an init script, and that playback still starts.

## 3. Storage usage UI

- [x] 3.1 Read `UIUX.md` and `web_app/tubio/README.md`. Add the offline-available marker style and the "Offline X of Y · Clear" row to the playlist sidebar footer, with its CSS in `tubio/static/style.css` and an in-page confirm dialog. Verify:
  - visually at 375px and at desktop width;
  - with a UI test showing that confirming clear empties the usage to zero and removes all markers.
- [x] 3.2 Add a short implementation note to `web_app/tubio/README.md`: offline saving lives in the shared service worker, and resync/delete must drop saved copies. Do not repeat the spec. Verify by reviewing the README diff.

## 4. Integration check

- [ ] 4.1 Run `uv run --locked pytest tests/unit -q -m "not ffmpeg"` and the Tubio UI tests. Then, on a phone-width iOS Safari or WebKit run, play a track, go offline and confirm that it seeks and auto-advances to the next saved track.
