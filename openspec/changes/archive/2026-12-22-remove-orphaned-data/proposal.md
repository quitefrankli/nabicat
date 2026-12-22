# Proposal

## Why

The production data directories hold files that no metadata references, mostly File Store thumbnails. Before File Store folders shipped (`9f2b90a`, 2026-07-14), deleting a file never deleted its thumbnail. Uploads interrupted by a killed worker, a failed metadata save after a blob was written, and Tubio downloads whose transcode or metadata write failed still leave files behind. Nothing finds these files, and every backup copies them.

## What Changes

- A new `remove-orphans` maintenance job finds and removes data files that a store's metadata no longer references. Admins run it like any other maintenance job, including from `scripts/api_helper.py maintenance remove-orphans [--apply]`, and it does a dry run by default.
- The base data interface gets an opt-in orphan scan. A store declares the directories it owns and the files its metadata references, and the base class finds and removes the rest safely. File Store and Tubio opt in now; other stores can opt in later without changing the job.
- Safety: the job never removes recently written files, which may belong to an upload or download in progress. It refuses to run against a store whose metadata file is missing, because every file would then look orphaned. It reports data referenced by metadata but missing on disk, and never changes it.
- Tubio's request-time cleanup stops sweeping its thumbnails directory itself. It still deletes the media of tracks it removes from metadata, and the orphan scan now takes care of any other unreferenced files in its directories.

## Capabilities

### New Capabilities
<!-- none -->

### Modified Capabilities
- `maintenance-jobs`: adds the requirement for a job that removes orphaned data files, including its safety rules and report.

## Impact

- `web_app/data_interface.py`: orphan scan hook and shared removal logic.
- `web_app/file_store/data_interface.py`, `web_app/tubio/data_interface.py`: implement the hook; Tubio's `cleanup_unused_resources` drops its directory sweep.
- `web_app/maintenance.py`: registers `remove-orphans`, which iterates `web_app/data_registry.py`.
- `web_app/config.py`: minimum orphan age.
- No API, script or dependency changes: the existing maintenance API and `api_helper.py maintenance` command are used as they are.
