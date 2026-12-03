# Tubio

Audio search, download, upload, trimming, playback, discovery, and playlist management under `/tubio`.

- `audio_downloader.py` handles YouTube search, video metadata, downloads, conversion, and progress reporting.
- Search runs the ordered duration fallback tiers configured by `TubioConfig.search_length_filter_sps`.
- Download progress lives in Redis with a TTL, so a poll handled by any worker sees it and records from failed downloads expire.
- Metadata writes use `DataInterface.edit_metadata`.
- Offline playback lives in the shared service worker (`web_app/static/service-worker.js`); `static/offline.js` mirrors which audio URLs are saved. Audio enters the worker cache only through `cacheManager.saveAudio`, which enforces the storage budget. Any action that replaces or removes a track's audio file must call `Tubio.offline.forget(audioSrc)`, so devices don't keep stale copies.
