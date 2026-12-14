## 1. Configuration and model

- [ ] 1.1 Add `encrypted_file_max_bytes` (16 MiB) to `FileStoreConfig`, with a config test that it fits inside `EncryptionConfig.max_frame_bytes` after base64 and framing
- [ ] 1.2 Add `encrypted: bool = False` to `FileMetadata`

## 2. Write path

- [ ] 2.1 Change `_stream_upload` to buffer up to the limit and seal small uploads with label `file_store/files/<crc>` before writing the temp file; return the `encrypted` flag and record it in `_save_file_metadata`
- [ ] 2.2 Seal generated thumbnails before their atomic write, regenerating any thumbnail that fails to open

## 3. Read path

- [ ] 3.1 Add `DataInterface.open_blob` and replace `get_file_path` / `get_folder_files` path returns with entry lookups (crc and metadata)
- [ ] 3.2 Switch download, preview, text preview, folder zip and thumbnail serving in `web_app/file_store/__init__.py` to `open_blob`, with sizes from metadata
- [ ] 3.3 Switch the file sync API pull in `web_app/api/__init__.py` to `open_blob`

## 4. Migration

- [ ] 4.1 Add `DataInterface.plaintext_files()` (the `*.json` walk, skipping hidden paths) and make the `encrypt-data` job iterate it
- [ ] 4.2 Override `plaintext_files` and `encrypt_plaintext_file` in the File Store data interface for small unflagged blobs (sealing them and setting the flag under the metadata lock) and for unsealed thumbnails

## 5. Docs and tests

- [ ] 5.1 Update the File Store README (blobs are read only through `open_blob`, and small blobs and thumbnails are encrypted), and add a `TODO.md` entry for replacing CRC blob names with random IDs
- [ ] 5.2 End-to-end tests with an unlocked key-holder:
  - small and large uploads round-trip through download, the sync API pull and a folder zip
  - no plaintext of a small upload exists on disk
  - a preview range request on an encrypted file returns 206 with the right bytes
  - a swapped blob gives an integrity error
- [ ] 5.3 Migration test:
  - plaintext small and large blobs, thumbnails and a hidden `.claude` file
  - the dry run lists only the small blob and the thumbnails
  - apply encrypts them and leaves the rest unchanged
  - a second apply reports nothing to do
- [ ] 5.4 Run `uv run --locked pytest tests/unit -q -m "not ffmpeg"` and `openspec validate encrypt-small-file-store-files --strict`; confirm both pass
