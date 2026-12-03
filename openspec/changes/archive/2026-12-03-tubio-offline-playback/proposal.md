# Proposal

## Why

Tubio streams every track from the server, so playback stops as soon as the device loses its connection (e.g. underground or in a lift), even for tracks the user has just listened to. The site already has a service worker and a browser-cache budget, but the worker skips the `Range` requests that `<audio>` elements send, so played audio is never kept on the device.

## What Changes

- Tracks the user plays in Tubio are automatically saved on the device, with no extra action needed.
- Saved tracks play, seek and auto-advance without a network connection, as long as the Tubio page is already open. Opening `/tubio` with no network is out of scope.
- Once the device's offline storage budget is full, no more tracks are saved. Nothing is removed automatically. Playback of unsaved tracks still streams normally while online.
- Tubio shows how much storage saved tracks use, lets the user clear them, and marks which tracks in the library are available offline.
- When the device is offline, the player skips tracks that aren't saved instead of stalling, and tells the user it did so.
- Saved copies stay correct: when a track is resynced or deleted, its saved copy is removed. Logging out still clears all saved data.

## Capabilities

### New Capabilities
- `tubio-offline-playback`: saving played Tubio tracks on the device, playing them offline, the storage budget and its controls, and keeping saved copies consistent with the library.

### Modified Capabilities
<!-- None: no existing spec covers Tubio or the service-worker cache. -->

## Impact

- `web_app/static/service-worker.js`: serve ranged audio requests from the cache, and measure usage from response sizes instead of reading every body.
- `web_app/static/cache-manager.js`: helpers to save a URL, check whether a URL is saved, and get usage against the budget.
- `web_app/tubio/static/player.js`, `script.js`, `style.css`, `templates/`: trigger saving on play, offline skip, offline-available markers, storage usage and clear control; drop saved copies on resync and delete.
- `web_app/config.py`: new Tubio constants (e.g. the offline storage budget, if it differs from `cache_browser_max_size_bytes`).
- No server API, data-model or dependency changes. The audio route already returns `public`, cacheable responses with an ETag.
- Tests: UI test(s) under `tests/ui/` covering save-on-play and offline playback.
