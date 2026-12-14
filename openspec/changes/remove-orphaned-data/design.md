# Design

## Context

Required behaviour is in `specs/maintenance-jobs/spec.md`; motivation is in proposal.md.

- File Store keeps content-addressed blobs in `file_store/files/<crc>` and lazily created thumbnails in `file_store/thumbnails/<crc>.jpg`. Uploads spool to `NamedTemporaryFile`s in `files/` outside the metadata lock, then `os.replace` them to `<crc>` inside `edit_metadata()`. `_cleanup_unreferenced` and `delete_user_data` already delete blobs and thumbnails when the last reference goes.
- Tubio keeps `tubio/audio/<crc>.m4a` (only for cached tracks) and `tubio/thumbnails/<crc>.jpg`. `save_audio` and the downloader write audio and thumbnails before metadata is upserted. `cleanup_unused_resources` removes the media of tracks it drops from metadata, then globs `thumbnails/*.jpg` and deletes any it doesn't recognise. That glob runs outside the lock and without an age check.
- Both stores are encrypted (`DataClass.ENCRYPTED`). `load_model` raises `EncryptedDataLocked` while the server is locked, and returns `None` if the metadata file is missing (callers then use an empty model).
- `web_app/data_registry.get_all_data_interfaces()` lists every store. `web_app/maintenance.py` registers jobs that take `dry_run` and return a `MaintenanceReport`.

## Goals / Non-Goals

**Goals:**
- A store opts in by describing its files; finding, filtering and deleting orphans lives once in the base class.
- Removal is never racing a writer: the check and the delete happen while no new reference can be committed.

**Non-Goals:**
- Running the job on a schedule. It can later be added to `scheduled-jobs` without changing the job itself.
- Repairing dangling metadata (it is only reported).
- Recursing into subdirectories, or opting in Loft, Todoist or Metrics.

## Decisions

### Opt-in scan hook on the base `DataInterface`

```python
@dataclass(frozen=True)
class OrphanScan:
    directories: tuple[Path, ...]
    referenced: frozenset[Path]  # keep these
    required: frozenset[Path]    # subset that must exist; reported if missing

class DataInterface:
    def orphan_metadata_path(self) -> Path | None:  # default None: not supported
    def orphan_scan(self) -> OrphanScan:            # called under that file's lock
    def remove_orphans(self, dry_run: bool) -> MaintenanceReport
```

A store opts in by returning its metadata file from `orphan_metadata_path()`. That file's lock guards the store's files, and its existence drives the missing-metadata guard. `orphan_scan()` is called inside the lock, loads the store's metadata through `load_model` (so encryption and locked behaviour are unchanged), and returns plain paths. `remove_orphans()` owns everything generic: taking the lock, the missing-metadata guard, listing top-level files in each directory, the age filter, dry run versus `atomic_delete`, and the report. A store's own code is limited to saying what it references.

- File Store: directories `files/`, `thumbnails/`; referenced `files/<crc>` and `thumbnails/<crc>.jpg` for every crc in `metadata.files`; required = the blobs.
- Tubio: directories `audio/`, `thumbnails/`; referenced `audio/<crc>.m4a` and `thumbnails/<crc>.jpg` for every crc in `metadata.audios`; required = the audio of tracks with `is_cached`.

Because the hook only returns sets of paths, a store whose file names do not follow its CRCs can still opt in.

Alternatives: a standalone job per store would duplicate the walking, age and safety logic, which are exactly the parts that are easy to get wrong. An abstract method that every store must implement would force stub implementations on stores with no files.

### Check and delete under the store's metadata lock

`remove_orphans` holds `_model_lock(metadata_path)` (the same lock `edit_metadata()` uses) while it computes the scan and unlinks. File Store commits a blob with `os.replace` inside that lock, so it cannot become referenced between the check and the delete. Directory listing and unlinking are fast, so this does not break the "no slow I/O under the lock" rule. The job does not take this lock across stores: each store is locked and processed in turn.

### Minimum age instead of tracking in-flight writes

Files written outside the lock (File Store spool files, Tubio audio and thumbnails written before their metadata, lazily created File Store thumbnails) are protected by `ConfigManager().orphan_min_age_s` (default 24h), compared against the file's mtime. Tracking in-flight work in Redis would be more precise but adds state to every writer for a job that runs rarely.

### Missing metadata guard

If the store's metadata file does not exist but any of its directories contains a file, the store fails with reason `metadata_missing` and nothing is removed. `orphan_scan` can't tell this case apart itself, because `load_model` returns `None` for a missing file and the store would then report an empty model. `EncryptedDataLocked` raised from `orphan_scan` fails that store with reason `locked`. In both cases the job carries on with the next store.

### Job and report

`remove-orphans` in `web_app/maintenance.py` instantiates each class from `get_all_data_interfaces()`, skips those whose `orphan_metadata_path()` is `None`, and merges their reports. Details are prefixed with the store's directory name and list relative paths (CRC-named files, not user content) with sizes. The summary states per-store counts and bytes. `failed` counts failed stores plus failed unlinks. Per-store outcomes are logged via `log_event` under the store's app (`<store>.orphan_cleanup_completed` with the dry-run flag, `<store>.orphan_cleanup_failed` with a reason code, `<store>.orphan_remove_failed` for a single unlink, each with `exc_info`/`error_type` when an exception was handled), with counts and bytes. The job runs inside the maintenance API request, so `log_event` attaches the request correlation ID that ties these events to the `maintenance.started`/`completed` events and their `run_id`. Job signatures stay as they are.

### Tubio's request-time cleanup

`cleanup_unused_resources` keeps deleting the audio and thumbnails of the crcs it removes from metadata, by name. It stops globbing `thumbnails/`. Anything else unreferenced is left to the age-checked job. This removes the race where a fresh thumbnail was deleted before its track's metadata was written.

## Risks / Trade-offs

- [A store's `referenced` set misses a legitimate file type, e.g. a future second rendition] → Only top-level files in directories the store explicitly lists are considered. The dry-run default and its listing are the review step before `--apply`. An end-to-end test per store builds real data through the store's own write methods and asserts that a dry run finds nothing.
- [A file is older than the minimum age but still in flight, e.g. a very slow upload] → 24h is far beyond the gunicorn timeout and any download, and the value is a config constant.
- [Holding the metadata lock while unlinking thousands of files] → Unlinks are fast. The lock has a timeout and will raise rather than hang. A first run on prod is a one-off, and requests waiting on the lock retry within `rmw_lock_blocking_timeout_s`.
- [Orphans in backups taken before the cleanup] → They are left there; backups rotate.

## Migration Plan

Deploy as usual. On prod, run `api_helper.py maintenance remove-orphans`, review the dry-run listing, then run it with `--apply`. Rolling back the code is safe; removed orphans are only recoverable from backups.
