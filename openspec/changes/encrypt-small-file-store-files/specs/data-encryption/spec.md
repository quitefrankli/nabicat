## MODIFIED Requirements

### Requirement: Data stores are classified as encrypted or unencrypted
Every data store SHALL be classified as encrypted or unencrypted. Todoist goals, Metrics data, Tubio metadata (track titles, source URLs, YouTube video IDs, playlists and playback trims), File Store metadata (file and folder names, paths, sizes, upload dates and types), File Store file contents of at most 16 MiB and all File Store thumbnails SHALL be encrypted. All other stored data, including Tubio audio files and thumbnails and File Store file contents larger than 16 MiB, SHALL be unencrypted.

#### Scenario: Encrypted store on disk
- **WHEN** a user saves a Todoist goal, a Metrics entry or a Tubio playlist, or uploads a file to File Store
- **THEN** the file holding its metadata contains no plaintext of the saved data or the file's name

#### Scenario: Small File Store file on disk
- **WHEN** a user uploads a file of at most 16 MiB to File Store, and its thumbnail is generated
- **THEN** neither the stored file nor its thumbnail contains the file's plaintext contents or image

#### Scenario: Large File Store file on disk
- **WHEN** a user uploads a file larger than 16 MiB to File Store
- **THEN** its contents are stored unencrypted, and its thumbnail, if any, is encrypted

#### Scenario: Unencrypted store on disk
- **WHEN** a user changes Loft or account data, or Tubio audio, Tubio thumbnails or File Store file contents larger than 16 MiB are stored
- **THEN** it is stored unencrypted, as before

### Requirement: Encrypted data is never persisted in plaintext
Encrypted data SHALL be written to disk or to Redis only in encrypted form, including in temporary upload files, in backups and in cached API responses. Logs SHALL NOT contain encrypted data, except that the error detail of a failed YouTube download may name the video.

#### Scenario: Todoist API replay cache
- **WHEN** a Todoist goals API mutation with an idempotency key is cached for replay
- **THEN** the cached response body is stored encrypted, and a replay returns the original response

#### Scenario: Small upload in progress
- **WHEN** a user uploads a file of at most 16 MiB to File Store, through the web or the file sync API
- **THEN** no file written while the upload is processed contains its plaintext contents

#### Scenario: Backup
- **WHEN** a backup is taken
- **THEN** the backup's Todoist, Metrics, Tubio and File Store metadata files, its File Store files of at most 16 MiB and its File Store thumbnails are encrypted, they restore in place, and the backup also contains the passphrase-wrapped keyring

#### Scenario: Tubio download in progress
- **WHEN** a user downloads a YouTube track and its progress is tracked
- **THEN** neither the progress URL nor the stored progress record contains the video ID or title

#### Scenario: Tubio logs
- **WHEN** Tubio logs an event about a track
- **THEN** the event identifies the track without its title, source URL or YouTube video ID

#### Scenario: File Store logs
- **WHEN** a user uploads, downloads, previews, renames, moves or deletes a file or folder, through the web or the file sync API
- **THEN** no log event, including the request's own start and completion events, contains the file or folder name or path

### Requirement: Existing encrypted data is migrated
A registered maintenance job SHALL encrypt existing plaintext files in encrypted stores, including File Store files of at most 16 MiB and File Store thumbnails. It SHALL ignore hidden files and folders inside a store. A dry run SHALL report how many files it would encrypt. Applying it SHALL require the server to be unlocked, SHALL leave already-encrypted files unchanged, and SHALL be idempotent.

#### Scenario: Apply while locked
- **WHEN** an admin applies the migration job while the server is locked
- **THEN** the job fails without changing any file

#### Scenario: Apply twice
- **WHEN** the migration job is applied twice while unlocked
- **THEN** the first run encrypts every plaintext file in encrypted stores and the second reports nothing to do

#### Scenario: Existing File Store files
- **WHEN** the migration job is applied while File Store holds plaintext files of 1 MiB and 20 MiB, each with a thumbnail
- **THEN** the 1 MiB file and both thumbnails are encrypted, the 20 MiB file is unchanged, and all four still download or display as before

#### Scenario: Hidden file in a store
- **WHEN** an encrypted store's directory contains a hidden file or folder, such as `.claude/settings.local.json`
- **THEN** the dry run does not list it and applying the job leaves it unchanged

## ADDED Requirements

### Requirement: Encrypted File Store files are served unchanged
Downloads, previews, folder zips, thumbnails and the file sync API's pull SHALL return the same bytes for an encrypted File Store file as for an unencrypted one. A preview SHALL honour byte-range requests either way. An encrypted file or thumbnail that fails its integrity check SHALL NOT be served, and the failure SHALL be logged.

#### Scenario: Download and pull
- **WHEN** a user downloads, or pulls through the file sync API, a file of at most 16 MiB
- **THEN** they receive exactly the bytes they uploaded

#### Scenario: Seeking in a preview
- **WHEN** the preview of an encrypted audio, video or PDF file requests a byte range
- **THEN** the response is a partial response with exactly that range of the original bytes

#### Scenario: Folder zip
- **WHEN** a user downloads a folder holding both encrypted and unencrypted files
- **THEN** the zip contains every file's original bytes

#### Scenario: Tampered file
- **WHEN** one encrypted File Store file is copied over another
- **THEN** downloading it fails with an integrity error, nothing is served, and the failure is logged
