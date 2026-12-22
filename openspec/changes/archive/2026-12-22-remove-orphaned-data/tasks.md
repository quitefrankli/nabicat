# Tasks

## 1. Shared orphan removal

- [x] 1.1 Add `orphan_min_age_s` (default 24h) to `ConfigManager` in `web_app/config.py` and verify `uv run --locked pytest tests/unit/test_config.py -q` passes
- [x] 1.2 Add `OrphanScan`, `orphan_metadata_path()` (default `None`), `orphan_scan()` and `remove_orphans(dry_run)` to the base `DataInterface` in `web_app/data_interface.py`, per design.md: lock on the metadata path, missing-metadata guard, top-level files only, age filter, dry run versus `atomic_delete`, and a per-store report listing missing required files. Verify with `tests/unit/test_data_interface.py` tests using a minimal opted-in test store: an old unreferenced file is listed by a dry run and removed on apply; referenced and recent files are kept; a missing metadata file with files present fails the store and removes nothing; a second apply finds nothing

## 2. File Store opts in

- [x] 2.1 Implement `orphan_metadata_path()`/`orphan_scan()` in `web_app/file_store/data_interface.py` (blobs and thumbnails of `metadata.files`; blobs required) and verify with an end-to-end test in `tests/unit/test_file_store.py`: upload images through the routes and render a thumbnail, then plant an old orphan thumbnail and spool file; a dry run lists only the planted files, applying removes them, and every uploaded file and its thumbnail still download

## 3. Tubio opts in

- [x] 3.1 Implement `orphan_metadata_path()`/`orphan_scan()` in `web_app/tubio/data_interface.py` (audio and thumbnails of `metadata.audios`; audio of cached tracks required) and verify in `tests/unit/test_tubio.py`: an old orphan audio file and thumbnail are removed on apply, tracks' audio and thumbnails are kept, and a cached track whose audio is missing is reported but its metadata is unchanged
- [x] 3.2 Remove the `thumbnails/*.jpg` sweep from `cleanup_unused_resources`, keeping by-name deletion of the media of crcs it drops from metadata. Verify that the existing Tubio cleanup tests pass and that a test shows a thumbnail without metadata yet survives `cleanup_unused_resources`

## 4. Maintenance job

- [x] 4.1 Register `remove-orphans` in `web_app/maintenance.py`: iterate `get_all_data_interfaces()`, skip stores whose `orphan_metadata_path()` is `None`, merge the reports, and count `EncryptedDataLocked` or missing metadata as a failed store without stopping. Log per-store outcomes with `log_event` (`<app>.orphan_cleanup_completed` / `<app>.orphan_cleanup_failed`, from the base `remove_orphans`). Verify with an end-to-end test that calls `POST /api/maintenance` as an admin: the default is a dry run that changes nothing, `dry_run: false` removes File Store and Tubio orphans, and a locked server reports both stores as failed and removes nothing
- [x] 4.2 Verify that `uv run --locked pytest tests/unit -q -m "not ffmpeg" -k "maintenance or orphan or file_store or tubio or data_interface"` passes

## Workflow follow-up

- On prod after deploy: run `scripts/api_helper.py maintenance remove-orphans`, review the listing, then rerun with `--apply`.
- Archive the change once it is deployed and verified.
