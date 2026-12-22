# Spec Delta

## ADDED Requirements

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
