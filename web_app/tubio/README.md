# Tubio

Audio search, download, upload, trimming, playback, discovery, and playlist management under `/tubio`.

- `audio_downloader.py` handles YouTube search, video metadata, downloads, conversion, and progress reporting.
- Search runs the ordered duration fallback tiers configured by `TubioConfig.search_length_filter_sps`.
- Download progress lives in Redis with a TTL, so a poll handled by any worker sees it and records from failed downloads expire.
- Metadata writes use `DataInterface.edit_metadata`.
