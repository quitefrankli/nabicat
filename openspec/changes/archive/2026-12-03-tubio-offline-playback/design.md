# Design

## Context

- The site-wide service worker (`web_app/static/service-worker.js`) already caches `/tubio/audio/<crc>` responses with stale-while-revalidate. But it returns early for any request with a `Range` header, and `<audio>` always sends one, so audio is never cached in practice.
- `/tubio/audio/<crc>` (`tubio/routes/media.py`) is served `public` with `max-age`, `ETag = crc`, and `Accept-Ranges`. A full GET with no `Range` header returns `200` with the whole file, which the worker's `isCacheableResponse` already accepts. No server change is needed.
- `CacheManager` (`web_app/static/cache-manager.js`) owns registration and messaging, and its `clearCache()` already runs on logout. The budget `cache_browser_max_size_bytes` (10 GiB) is passed to it through `root_base.html` but not enforced anywhere.
- The worker's `getCacheSize` reads every cached body into memory with `arrayBuffer()`. That is unusable at audio scale.
- `player.js` sets `audio.src = item.dataset.audioSrc` in one place and has a central `error` handler and queue advance (`handleEnded` / `playQueueEntry`).
- Track rows carry `data-audio-crc` and `data-audio-src`.

## Goals / Non-Goals

**Goals:**
- Save tracks and serve them from the cache in the existing worker and `CacheManager`. Do not add a second worker or storage layer.
- Measure storage with no memory cost per byte stored.

**Non-Goals:**
- Caching authenticated HTML or playlist JSON, or a PWA manifest or installability.
- Syncing saved tracks across devices, or any server-side record of what a device has saved.
- Least-recently-used eviction.

## Decisions

1. **Save through a worker message, not a page `fetch`.** When playback starts, `player.js` calls `cacheManager.saveAudio(url)`. The worker handles the `saveAudio` message as follows:
   - skip if the URL is already cached;
   - do a full `fetch` with no `Range`, bypassing the HTTP cache (`cache: 'no-store'`). Otherwise Chromium can answer with the media element's partial `206` entry;
   - check the budget against the response's `Content-Length`, and cancel the body if it doesn't fit;
   - `cache.put` the response;
   - reply `{saved, reason}`.

   Audio has its own path list (`cache_offline_audio_path_prefixes`), separate from the stale-while-revalidate public media (now thumbnails only). That means audio enters the cache only through this budgeted save.

   The worker runs saves one at a time through a promise chain, so concurrent plays can't both pass the budget check.

   *Alternative:* a plain page `fetch(url)` already goes through `cacheWithUpdate` and would be cached. But the budget would then have to be enforced inside the generic fetch path, and the page would get no result to update its markers with.
2. **Serve `Range` requests from the cache.** For public-media audio URLs with a `Range` header, the worker looks the URL up in the cache, ignoring the `Range` header.
   - On a hit, it builds a `206` from `blob.slice()` with `Content-Range`, `Content-Length` and `Accept-Ranges`. A `bytes=0-` request also gets a `206`, because Safari requires `206` for media.
   - On a miss, it passes the request through to the network unchanged, as today, and does not cache the partial response.

   Cached hits are not revalidated. The URL is immutable per crc, and the explicit invalidation in decision 5 covers resync and delete.
   *Alternative:* play every track from a fully fetched blob URL. Rejected because the first play would wait for the whole download to finish before starting.
3. **Usage from `Content-Length`.** `getCacheSize` sums the `Content-Length` header of each cached response, falling back to the blob size only when the header is missing. It no longer reads bodies into memory. The budget check uses the smaller of:
   - `cache_browser_max_size_bytes`, which the page already has in its cache config and sends with each `saveAudio` message. The worker needs no extra placeholder, and the budget can be overridden per page in tests;
   - the `quota − usage` reported by `navigator.storage.estimate()`.

   The budget covers the whole worker cache, not a separate Tubio budget. Static assets are negligible next to audio, and one constant is simpler.
4. **Offline detection in the player.** Before starting a queue entry, if `navigator.onLine === false`, the player checks whether the track is saved, using `caches.match` from the page. Unsaved entries are skipped forward through the queue, and one toast reports the skip.
   The guard sits in `requestPlayback`, so every entry point (queue, single track, surprise playlist) checks before loading, and a media-error backstop isn't needed. When `navigator.onLine` wrongly reports online, an unsaved track fails with the existing "Playback could not start" message.
   *Alternative:* probe the network. Rejected as slower, and it adds noise.
5. **Invalidation on the client.** After a successful resync or delete response, `script.js` calls `cacheManager.removeFromCache(audioUrl)`. That message already exists in the worker.
   Logout already clears all `nabicat-cache-*` caches.
   The marker set is refreshed after each save or removal.
6. **Markers and the storage control.**
   - On load, and after library HTML is replaced, the page lists the cache keys once, builds the set of saved crcs, and toggles a class on matching rows. This is plain CSS state, so it adds no network requests.
   - A compact "Offline X of Y · Clear" row sits in the playlist sidebar footer. It follows UIUX.md and ui-platform-support: touch targets of 40px or more, it fits at 375px, and the confirm uses an in-page dialog, not `window.confirm`.
   - All of this is hidden when `cacheManager.isAvailable()` is false.
7. **Request persistent storage.** On the first successful save, the page calls `navigator.storage.persist()` once, so the browser is less likely to evict saved tracks under storage pressure.
8. **No server logging changes.** No server state changes. The existing `tubio.audio_served` event already records full and ranged fetches, including the background save's GET.
9. **Constants.** The service-worker cache version is bumped (`cache_service_worker_version`), so clients pick up the new worker and drop old caches. Saving a whole file can outlast the normal message timeout, so it uses its own `cache_service_worker_save_timeout_ms`.

## Risks / Trade-offs

- [The first play of a track downloads it twice: once streaming, once for the background save] → This is a one-time cost per track per device. It is acceptable for files that are at most about 10 minutes long (`max_video_length`).
- [iOS Safari can evict script-writable storage after about 7 days without a visit, and ignores `persist()` for non-installed sites] → Documented as a known limitation. Tracks are saved again the next time they play online.
- [Slicing a large cached `Blob` for each range request] → `Blob.slice` is lazy and needs no copy, so its cost is independent of file size.
- [`navigator.onLine` can say "online" when there is no real connectivity] → The media-error backstop in decision 4 covers this.
- [Bumping the cache version clears existing cached static assets once] → They are refetched on the next load, so the impact is negligible.

## Migration Plan

This is a client-only rollout through the normal deploy. The bumped worker version activates on the next page load and deletes old caches. To roll back, revert the change. The older worker version clears the newer cache on activation, because the cache name changes.
