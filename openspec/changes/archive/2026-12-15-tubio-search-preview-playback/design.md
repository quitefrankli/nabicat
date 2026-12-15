# Design

## Context

Discover already plays songs that aren't in the library. Its pieces are:

- `reserve_audio_metadata` (`routes/surprise.py`) adds an uncached `AudioMetadata` entry for a YouTube video, reusing an existing entry with the same video ID.
- The entry goes into a temporary `Playlist` stored under `surprise_playlist_storage_key`. A playlist counts as temporary when `last_active` is set. `UserMetadata.get_playlists()`, backups and `get_cached_yt_vid_ids(user)` already skip temporary playlists.
- `POST /tubio/audio/<crc>/cache` converts an uncached entry on demand. It allows tracks in the user's regular playlists or in the active Discover playlist, and refreshes that playlist's `last_active`.
- `DataInterface.cleanup_unused_resources()` deletes every expired temporary playlist, whatever its key, then deletes audio, thumbnails and trims no playlist refers to.

The Discover-specific parts are the `get/set/pop_surprise_playlist` helpers, `_surprise_is_expired`, and the access checks in `cache_audio`, `_resolve_surprise_seed` and `favourite_surprise_track`. They all name the Discover playlist directly.

In `player.js`, playback goes through `.playlist-track` DOM items. Moving to the next track happens only in queue mode (regular playlists) or Discover mode. When a track ends and neither mode is active, `handleEnded` does nothing, so playback stops.

## Goals / Non-Goals

**Goals:**
- The search playlist reuses Discover's storage, conversion, expiry and cleanup, without copying them.
- One access rule for temporary tracks, used by every route that touches them.
- Small changes to `player.js`: one new single-track play path, no new playback mode.

**Non-Goals:**
- Saving the "Played from search" panel as a playlist, or playing it as a queue (no Play All).
- Changing Discover's behaviour or its routes' URLs.
- Changing the existing "Add To Favourites" download flow on search results.

## Decisions

### 1. Temporary playlists are generic over a storage key
Replace `get_surprise_playlist`, `set_surprise_playlist` and `pop_surprise_playlist` with `get_temporary_playlist(key)`, `set_temporary_playlist(key, playlist)` and `pop_temporary_playlist(key)` on `UserMetadata`. Move the expiry check to `Playlist.is_expired(now)`, used by `cleanup_unused_resources` and by the routes in place of `_surprise_is_expired`. `get_temporary_playlist` returns `None` for a missing or expired playlist, so callers can't forget the expiry check.

*Alternative:* add `get/set/pop_search_playlist` next to the Discover ones. That duplicates three methods and the expiry check for each new temporary list, so I rejected it.

### 2. One access rule: `UserMetadata.touch_accessible(crc, now)`
This returns whether the user may use the track: it is in a regular playlist or in an active temporary playlist. It also sets `last_active` on every active temporary playlist that holds the track. `cache_audio`, `_resolve_surprise_seed` and both favourite routes use it, so Suggest more and on-demand conversion work for search tracks with no code specific to search. It must be called inside `edit_metadata()` so the `last_active` change is saved.

### 3. Routes (in `routes/search.py`)
- `POST /tubio/search/play` with `video_id` and `title`. It validates `video_id` against `TubioConfig.youtube_video_id_pattern` (new; no video ID is validated anywhere today) and requires a title. Inside one `edit_metadata()` block it reserves the entry with `reserve_audio_metadata`, moves or prepends its crc in the search playlist (creating the playlist if there is none or it expired), trims the list to `search_playlist_max_tracks`, and sets `last_active`. Then it runs `cleanup_unused_resources()`, which drops songs that fell off the end, and returns `{crc, track_key, playlist: {html}}`. The client plays the returned track.
- `POST /tubio/search/tracks/<crc>/favourite` adds an accessible track from the search playlist to Favourites and returns the panel HTML and `library_html`. The Discover favourite route and this one share one helper, `_favourite_temporary_track(storage_key, crc)`, which does the check, the write and the logging. Each route only names its playlist and renders its own panel.
- `index` renders the active search panel (if any) into the Search tab, so a reload shows it without a separate GET route.
- `reserve_audio_metadata` stays where it is but loses the "surprise" wording in its log events (`tubio.temporary_metadata_reused` / `_reserved`), because both playlists use it.

Running cleanup on every play keeps the rule "a song falls off the end, so its audio goes away" in one place. When nothing changed it is a single metadata read, because `edit_model` skips writes that change nothing.

### 4. Rendering: a third `playlist_panel` kind, `search`
`playlist_components.html` gains `kind="search"`. Compared with `surprise` it has a search icon, no Play All and no Save. Its track rows have the same actions (View Source, Suggest more, Favourite), and the play button uses `data-tubio-action="toggle-search-track"`. The track key keeps the existing `kind:name:crc:occurrence` form, so a re-rendered panel still matches the loaded track. A `search_playlist.html` wrapper mirrors `surprise_playlist.html`. The Favourite button's `data-tubio-action` comes from the kind, so the one track component keeps serving every kind.

### 5. Player: one single-track path
`player.js` gains `playSingleTrack(item)`. It leaves Discover and queue mode (`exitSurpriseMode()`, `queue.active = false`, `resetPlaylistButtons()`), shows the spinner and calls `convertTrack(item)` if the track isn't cached, then calls `requestPlayback(item)` with the empty context. If the item is already the loaded track, it toggles pause and resume like `toggleTrack`. With no mode active, `handleEnded`, `nextTrackItem` and `nextTrack` already stop or do nothing, and single-track loop already restarts, so they don't change.

`player.js` also handles the `play-search-result` action, because it must unlock audio during the tap (see below). It calls `/tubio/search/play`, replaces the `#search-played` panel, calls `Tubio.player.reconcileDom()`, and hands the new row to `playSingleTrack`. The favourite action for search rows posts to the search favourite route and replaces both the panel and the library.

### 6. Configuration
New in `TubioConfig`: `search_playlist_name = "Played from search"`, `search_playlist_storage_key = "__search_playlist__"`, `search_playlist_max_tracks = 20`, `youtube_video_id_pattern = r"[A-Za-z0-9_-]{11}"`. Rename `surprise_playlist_inactivity_ttl_s` to `temporary_playlist_inactivity_ttl_s` and `surprise_media_rate_limit` to `temporary_media_rate_limit`, because both temporary playlists use them now. That's 9 references; the values stay the same.

### 7. Logging
New events, none of which carry video IDs or titles: `tubio.search_play_completed` (crc, `tracks`, `replayed`), `tubio.search_play_rejected` (reason `missing_fields` / `invalid_video_id`), `tubio.search_play_failed` (`exc_info`, `error_type`), and `tubio.search_favourite_completed/rejected/failed` from the shared favourite helper (the kind is part of the event name, so Discover keeps its `tubio.surprise_favourite_*` names).

## Risks / Trade-offs

- [iOS WebKit (Safari and Chrome) blocks `play()` that starts long after the tap, as it does after the `/search/play` request and conversion] → During the tap, `unlockAudio()` plays a short silent clip (`static/silence.wav`) on the shared `<audio>` element if it has never played; WebKit then allows the later `play()`. `ensureCached` calls it too, so Discover's uncached tracks get the same fix. If playback is still blocked, `handlePlaybackFailure` shows "Press play to retry".
- [Running cleanup on every search play costs a metadata read] → Writes are skipped when nothing changed; metadata is small.
- [A user can play songs from search much faster than they could add them before, and each one is a conversion] → The play route and on-demand conversion are both limited by `temporary_media_rate_limit`; at most 20 search entries per user are kept.

## Migration Plan

No data migration. Existing Discover playlists keep their storage key. Deploy as usual. Rolling back leaves `__search_playlist__` entries in metadata; the old code treats them as temporary playlists, which cleanup deletes once they expire.
