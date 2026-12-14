## Why

File Store already encrypts its metadata, but file contents and thumbnails are stored in plaintext, so a copy of the disk or a backup still reveals users' photos and documents. Most of those files are small. A whole-file seal through the existing key-holder can encrypt them without a streaming format.

## What Changes

- File Store file contents up to 16 MiB are encrypted at rest. Larger files stay unencrypted.
- All File Store thumbnails are encrypted, because a thumbnail would otherwise reveal an encrypted image.
- Small files are encrypted before they first reach disk, so no plaintext copy is ever written, not even a temporary one.
- Downloads, previews (including byte-range requests for audio, video and PDF), folder zips, thumbnails and the file sync API return the original bytes whether a file is encrypted or not.
- The `encrypt-data` maintenance job also encrypts existing small File Store files and thumbnails. It now ignores hidden files and folders inside a store (for example a stray `.claude/settings.local.json`), which are not store data.

Out of scope:
- Files larger than the limit.
- Blob file names, which remain the content CRC.
- Tubio audio and thumbnails.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `data-encryption`:
  - File Store contents up to the size limit, and all File Store thumbnails, move from unencrypted to encrypted.
  - Small uploads never touch disk in plaintext.
  - Encrypted files are served unchanged.
  - The migration covers File Store files and skips hidden paths.

## Impact

- `web_app/file_store/`:
  - The data interface's upload, blob read and thumbnail paths, plus the `FileMetadata` model.
  - The download, preview, folder-zip and thumbnail routes.
- `web_app/api/__init__.py`: the file sync API's pull.
- `web_app/encryption/maintenance.py` and `web_app/data_interface.py`: the migration's file discovery.
- `web_app/config.py`: the new encryption size limit in `FileStoreConfig`.
- File Store README and tests.
- No new dependencies.
- Memory use: each request for an encrypted file holds it in memory a few times over, up to about 64 MiB for a 16 MiB file.
- After migration, rolling back to a release without this change would serve encrypted bytes for small files.
