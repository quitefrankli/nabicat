# Tasks

## 1. Generic temporary playlists

- [x] 1.1 Add the search-playlist constants and `youtube_video_id_pattern` to `TubioConfig`, and rename `surprise_playlist_inactivity_ttl_s` → `temporary_playlist_inactivity_ttl_s` and `surprise_media_rate_limit` → `temporary_media_rate_limit` at every reference; verify `grep -rn "surprise_playlist_inactivity_ttl_s\|surprise_media_rate_limit" web_app tests` returns nothing
- [x] 1.2 Replace `get/set/pop_surprise_playlist` with `get/set/pop_temporary_playlist(key)`, add `Playlist.is_expired(now)` and `UserMetadata.touch_accessible(crc, now)`, and use them in `cleanup_unused_resources` and every Discover route in place of `_surprise_is_expired` and the inline access checks in `cache_audio`, `_resolve_surprise_seed` and the favourite route; verify the existing Discover tests pass unchanged apart from the renamed helpers (`uv run --locked pytest tests/unit/test_tubio_surprise.py tests/unit/test_tubio.py -q -m "not ffmpeg"`)
- [x] 1.3 Rename `reserve_audio_metadata`'s log events to `tubio.temporary_metadata_reused/reserved` and move the Discover favourite logic into `_favourite_temporary_track(storage_key, crc)` with `kind` in its events; verify the existing favourite test still passes

## 2. Search play and favourite routes

- [x] 2.1 Add `POST /tubio/search/play` (validation, reserve, move-to-top, cap, `last_active`, cleanup, `log_event` for completed/rejected/failed with no video IDs or titles, `temporary_media_rate_limit`), and `POST /tubio/search/tracks/<crc>/favourite` using the shared helper. Add an end-to-end test in `tests/unit/test_tubio_search_playback.py` that uses a real temporary `DataInterface` and the Flask client. It plays a result and checks that Favourites is unchanged and the panel lists it; replays it and checks it moves to the top with no duplicate; plays past 20 songs and checks the oldest is dropped and its metadata removed; favourites a panel song and checks it survives expiry and cleanup; and checks that an invalid video ID returns 400 and another user's or an expired crc returns 404 from the cache and favourite routes
- [x] 2.2 Check that Suggest more seeds Discover from a search-panel song by adding a case to the seeded-generation test in `test_tubio_surprise.py`; verify it passes

## 3. Rendering

- [x] 3.1 Add the `search` kind to `playlist_panel` (search icon, no Play All or Save, Favourite action chosen by kind, `toggle-search-track` play action), a `search_playlist.html` wrapper, a `#search-played` container in the Search tab of `index.html`, and have `index` render the active panel; verify with a test that loads `/tubio/` with an active search playlist and checks the panel is in the Search tab and absent from the Playlists tab, and with the existing shared-track-component test
- [x] 3.2 Add a Play button to each result in `search_results.html` (`data-tubio-action="play-search-result"`, `data-video-id`, `data-title`) next to Add To Favourites, styled with the existing button classes and at least 40px touch targets; verify in the search-results render test

## 4. Client playback

- [x] 4.1 Add `playSingleTrack(item)` and the `toggle-search-track` action to `player.js` (leave queue and Discover mode, convert with spinner if uncached, request playback, toggle pause/resume when already loaded); verify on the debug server that a panel song plays, pauses, resumes, stops at its end, and repeats with single-track loop
- [x] 4.2 Add the `play-search-result` and search favourite actions to `script.js` (post, replace `#search-played`, `reconcileDom`, play the returned row, show errors through `notify`); verify on the debug server that playing a search result fills the panel and plays the song, a failed fetch shows an error, and Favourite updates both the panel and the Playlists tab
- [x] 4.3 Check the Search tab at 375px width and on a touch device (iOS Safari if available) per `ui-platform-support`, including playback starting after a conversion; result: confirmed working by the user on an iPhone in production on 2026-12-15

## 5. Documentation

- [x] 5.1 Update `web_app/tubio/README.md` to describe temporary playlists as generic (storage key, `touch_accessible`, cleanup) instead of Discover-only, without repeating spec content; verify by reading it that the README tells a developer how to add a temporary list and which access helper to use
