# maintenance-jobs Specification

## Purpose
One-off data backfills and fixes that admins run through the API instead of over SSH, limited to vetted jobs that default to making no changes.

## Requirements

### Requirement: Only registered jobs can run
The admin maintenance API SHALL list the registered maintenance jobs with their descriptions, and SHALL run only a registered job named in the request. It SHALL never execute code supplied in the request. Non-admins SHALL be rejected.

#### Scenario: List jobs
- **WHEN** an admin calls the maintenance API without a job name
- **THEN** the response lists every registered job's name and description

#### Scenario: Unknown job
- **WHEN** an admin names a job that is not registered
- **THEN** the request is rejected and nothing runs

### Requirement: Dry run by default
A maintenance job SHALL run as a dry run unless the request explicitly sets `dry_run` to false. A dry run SHALL make no changes and SHALL report what it would change. A `dry_run` value that is not a boolean SHALL be rejected.

#### Scenario: Default request
- **WHEN** an admin runs a job without specifying `dry_run`
- **THEN** the job reports what it would change and changes nothing

#### Scenario: Apply
- **WHEN** an admin runs a job with `dry_run` set to false
- **THEN** the job makes its changes and reports them, including how many items failed

### Requirement: Jobs are safe to re-run
Every maintenance job SHALL be idempotent: running it again after it has completed SHALL find nothing left to change.

#### Scenario: Second apply
- **WHEN** a job is applied twice in a row
- **THEN** the second run reports no remaining work

### Requirement: Runs are auditable
Every run SHALL get a run ID, and its start and its completion or failure SHALL be logged with the job name, the dry-run flag, the acting admin and the run ID.

#### Scenario: Job fails
- **WHEN** a job raises an error
- **THEN** a failure event with the run ID and error type is logged and the API reports the failure

### Requirement: Orphaned data files can be removed
A `remove-orphans` maintenance job SHALL find, in every data store that supports it (at least File Store and Tubio), the files in that store's data directories that its metadata does not reference, and SHALL remove them when applied. It SHALL never remove a file that the metadata references.

#### Scenario: Leftover thumbnail
- **WHEN** an admin applies `remove-orphans` and a File Store thumbnail belongs to no stored file
- **THEN** the thumbnail is removed and every file still in File Store, and its thumbnail, is kept

#### Scenario: Leftover Tubio audio
- **WHEN** an admin applies `remove-orphans` and a Tubio audio file belongs to no track in Tubio's metadata
- **THEN** the audio file is removed and every track's audio and thumbnail is kept

#### Scenario: Dry run
- **WHEN** an admin runs `remove-orphans` without setting `dry_run` to false
- **THEN** the job lists the files it would remove and removes nothing

### Requirement: Recently written files are not orphans
The `remove-orphans` job SHALL keep any unreferenced file written more recently than a configured minimum age, so that uploads, downloads and transcodes in progress are never removed.

#### Scenario: Upload in progress
- **WHEN** `remove-orphans` is applied while an unreferenced file in a store's data directory was written within the minimum age
- **THEN** the file is kept and is not listed as an orphan

### Requirement: Stores without metadata are not cleaned
The `remove-orphans` job SHALL skip and count as failed any store whose metadata file is missing while its data directories contain files, and any encrypted store while the server is locked. It SHALL remove nothing from such a store and SHALL still process the other stores.

#### Scenario: Metadata file missing
- **WHEN** `remove-orphans` is applied and File Store's metadata file is missing but File Store has files on disk
- **THEN** no File Store file is removed, File Store is reported as failed, and the other stores are processed

#### Scenario: Server locked
- **WHEN** `remove-orphans` is applied while the server is locked
- **THEN** nothing is removed from any encrypted store and each such store is reported as failed because the server is locked

### Requirement: Orphan removal is reported per store
The `remove-orphans` report SHALL state for each store how many orphaned files it found or removed and their total size, and SHALL list files that the metadata says are stored but that are missing on disk, without changing the metadata. A missing thumbnail or an uncached Tubio track is not missing data.

#### Scenario: Referenced file missing
- **WHEN** `remove-orphans` runs and Tubio's metadata marks a track as cached but its audio file is missing
- **THEN** the report lists the missing file, and the track and its metadata are left unchanged
