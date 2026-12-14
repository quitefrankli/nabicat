## Context

The motivation is in proposal.md (Why).

File Store keeps each distinct upload once, as `file_store/files/<crc>`, shared by every user who uploaded the same bytes. Its metadata, including the per-blob `FileMetadata`, is already an encrypted store. Thumbnails live in `file_store/thumbnails/<crc>.jpg`.

Today, uploads are streamed to a named temp file in `files/` and renamed into place under the metadata lock. Six code paths read a blob directly by its path:

- download
- preview (`send_file(..., conditional=True)`)
- text preview
- folder zip (`archive.write(path)`)
- thumbnail generation (PIL)
- the file sync API's pull

The key-holder seals and opens whole payloads over its socket. A payload is base64 inside a JSON frame capped at 64 MiB (`EncryptionConfig.max_frame_bytes`).

## Goals / Non-Goals

**Goals:**
- Small blobs and all thumbnails are sealed with the existing cipher and key-holder.
- Readers go through one blob API instead of touching blob paths.

**Non-Goals:**
- A streaming or chunked format for large files.
- Moving the data key out of the key-holder.
- Renaming blobs away from their CRC.

## Decisions

### Whole-file seal below a configured limit
`FileStoreConfig.encrypted_file_max_bytes = 16 MiB`. Each blob at or below the limit is sealed as one unit through `encryption_client.encrypt`, with the blob's store label (`file_store/files/<crc>`) as associated data. Thumbnails are sealed the same way, with label `file_store/thumbnails/<crc>.jpg`.

The limit must leave room for base64 and framing inside `max_frame_bytes`. A config test asserts `limit * 4/3 + 1 MiB < max_frame_bytes`.

Alternative: a chunked format with per-chunk nonces, which would encrypt every file and let range requests decrypt only the chunks they need. Rejected for now. It is several times the code, needs streaming key-holder operations or the key in the web workers, and complicates range requests. Most private files (photos, documents) are below the limit.

### Per-blob `encrypted` flag in `FileMetadata`
`FileMetadata.encrypted: bool = False` records how a blob is stored. Readers decide from metadata, which is already loaded and is itself encrypted. Existing blobs read as `False` until migrated.

Alternative: check each blob for the `NCP1` magic. Rejected, because a large plaintext file that happens to start with the magic would be misread as encrypted.

Thumbnails carry no flag. They are always sealed once migrated, and before migration the thumbnail reader regenerates a thumbnail that fails to open, so no state is needed.

### Encrypt before the blob first reaches disk
`_stream_upload` reads into memory up to the limit, computing the CRC and size as it goes:

- **The upload stays within the limit:** seal the buffer, using the CRC-derived label, and write the sealed bytes to the named temp file.
- **The upload exceeds the limit:** write the buffer, then the rest of the stream, to the temp file as plaintext, as today.

It returns `(temp_path, crc, size, encrypted)`. `_save_file_metadata` is unchanged apart from recording the flag. The encryption happens before the metadata lock, as AGENTS.md requires for slow work.

Memory holds at most one upload's buffer at a time, even for folder uploads of thousands of files, because each upload is streamed and sealed before the next one is read.

Alternative: spool to disk and seal afterwards. Rejected, because it leaves plaintext in freed disk blocks, which breaks "never persisted in plaintext".

### One read API: `open_blob`
`DataInterface.open_blob(crc) -> BinaryIO` returns:
- a `BytesIO` of the decrypted bytes for a flagged blob, or
- the open file for an unencrypted one.

Sizes come from `FileMetadata.size`, never from `stat()`. `get_file_path` / `get_folder_files` become entry lookups that return `crc` and metadata instead of paths, so no caller can bypass `open_blob`.

How each reader changes:
- **Download and preview:** `send_file(blob, ...)`. I checked Flask 3.1: `send_file` on a `BytesIO` with `conditional=True` answers `Range` with a 206, so range requests need no custom code.
- **Text preview:** reads from the stream.
- **Folder zip:** copies each blob into `archive.open(name, 'w')`.
- **Thumbnail generation:** gives the stream to PIL and seals the JPEG before an atomic write.
- **File sync API pull:** uses the same `send_file` path.

### Migration discovery per store
The base `DataInterface` gains `plaintext_files() -> Iterator[Path]`:
- The default is today's `*.json` walk of `store_directory()`, now skipping any path with a component starting with `.` relative to the store directory.
- File Store overrides it to also yield unflagged blobs within the limit and unsealed thumbnails.

`encrypt_plaintext_file(path)` stays the single per-file operation. File Store overrides it for blobs and thumbnails:
- **Blobs:** under the metadata lock, re-check the flag, seal the blob atomically, then set `encrypted=True`.
- **Thumbnails:** seal them.

The job in `web_app/encryption/maintenance.py` simply iterates `plaintext_files()`. The `json.loads` guard stays on the JSON path only.

### Integrity failures
`client.decrypt` raises `EncryptedDataIntegrityError` for a blob or thumbnail. The existing app-wide handler returns 500 and logs `encryption.integrity_failed`, so nothing new is needed.

## Risks / Trade-offs

- **[Memory]** Each request for a 16 MiB encrypted file holds about 64 MiB at its peak: the sealed bytes, the base64 copies in the socket frames, and the plaintext. With 4 workers that is about 256 MiB on a 24 GB host, which is acceptable. The limit is a single constant if it needs lowering.
- **[Thumbnail grid latency]** A gallery page makes one key-holder call per roughly 20 KB thumbnail. The key-holder is a threaded server and AES-GCM is fast, so the overhead should be small. Check it on the debug server before deploying.
- **[Large files stay plaintext]** Mostly videos. The spec states the limit, so the boundary is explicit rather than implied.
- **[CRC file names]** A blob's name and size can confirm that a known file is stored. This is out of scope, with a TODO entry for random blob IDs.
- **[Rollback after migration]** Older code would serve sealed bytes for migrated blobs, and older code drops the unknown `encrypted` field on its next metadata write. → Treat applying the migration as the point of no return. Before applying, a rollback is safe, because flagged blobs exist only for new uploads. Note this in the deploy steps.

## Migration Plan

1. Deploy. New small uploads and thumbnails are sealed. Existing blobs are still unflagged and are served as plaintext.
2. Check gallery and preview behaviour on the live site.
3. Run `.venv/bin/api-helper maintenance encrypt-data` as a dry run and review the counts. Hidden paths should no longer appear.
4. Unlock the server, then run it with `--apply`.
5. Take a fresh backup, since older backups still hold plaintext copies.

Rollback before step 4: redeploy the previous commit. Blobs uploaded in the meantime are sealed and would not be readable by the old code. They are few, and can be re-uploaded or decrypted by checking out this release.
