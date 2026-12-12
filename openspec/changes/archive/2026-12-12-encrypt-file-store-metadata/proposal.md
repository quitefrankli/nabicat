## Why

File Store's metadata (file names, folder structure, sizes and upload dates) reveals what each user stores to anyone with a copy of the disk or a backup. This change encrypts the metadata as a first step; the file contents and thumbnails follow in later changes.

## What Changes

- File Store metadata (file and folder names, paths, sizes, upload dates and types) becomes encrypted data. File contents and thumbnails stay unencrypted for now.
- File Store becomes unavailable while the server is locked. Pages show the locked page, and in-page requests and the file sync API (`/api/push`, `/pull`, `/delete`, `/list`) return 503.
- Logs no longer contain file names or paths, including the paths of File Store request URLs.
- Backups of File Store keep working while locked, because they copy the encrypted metadata as is.

## Capabilities

### New Capabilities

_None._

### Modified Capabilities

- `data-encryption`: File Store metadata is encrypted, its locked-mode behaviour is defined, and logs exclude file names and paths.

## Impact

- File Store data interface, blueprint and log events; sync API log events; request logging; Tubio's locked-mode wiring, which now shares a helper with File Store.
- Existing File Store metadata is migrated by the `encrypt-data` maintenance job.
