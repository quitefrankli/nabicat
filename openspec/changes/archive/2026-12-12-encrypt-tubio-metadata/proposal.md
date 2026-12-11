## Why

Tubio's metadata (track titles, source URLs, YouTube video IDs, playlists and playback trims) reveals a user's listening library to anyone with a copy of the disk or a backup, but it was stored unencrypted while Todoist and Metrics were encrypted.

## What Changes

- Tubio's track metadata, playlists and playback trims become encrypted data. Audio files and thumbnails stay unencrypted.
- Tubio becomes unavailable while the server is locked: pages show the locked page, and its in-page requests get a 503 error.
- Tubio logs and transient state no longer hold track titles, source URLs or YouTube video IDs. The one exception is the error detail of a failed YouTube download, which may name the video.
- **BREAKING**: a backup taken while the server is locked now fails, since Tubio's backup needs the key.
- Any backup failure now emails the alert address.
- Account deletion is refused while the server is locked, so an account is never left partly deleted.

## Capabilities

### New Capabilities

_None._

### Modified Capabilities

- `data-encryption`: Tubio metadata is encrypted. Locked mode covers Tubio, refuses account deletion and fails backups. The log rule gains the failed-download exception.
- `scheduled-jobs`: a failed backup sends an alert email.

## Impact

- Tubio data interface, blueprint, download progress, logging and client script.
- Account deletion and the backup job.
- Existing Tubio metadata is migrated by the `encrypt-data` maintenance job.
