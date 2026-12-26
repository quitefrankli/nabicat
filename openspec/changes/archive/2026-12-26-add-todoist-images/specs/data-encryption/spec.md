# Spec Delta

## MODIFIED Requirements

### Requirement: Data stores are classified as encrypted or unencrypted
Every data store SHALL be classified as encrypted or unencrypted. Todoist goals and their images, Metrics data, Tubio metadata (track titles, source URLs, YouTube video IDs, playlists and playback trims), File Store metadata (file and folder names, paths, sizes, upload dates and types), File Store file contents of at most 16 MiB and all File Store thumbnails SHALL be encrypted. All other stored data, including Tubio audio files and thumbnails and File Store file contents larger than 16 MiB, SHALL be unencrypted.

#### Scenario: Encrypted store on disk
- **WHEN** a user saves a Todoist goal, a Metrics entry or a Tubio playlist, or uploads a file to File Store
- **THEN** the file holding its metadata contains no plaintext of the saved data or the file's name

#### Scenario: Goal image on disk
- **WHEN** a user attaches an image to a Todoist goal or progress entry
- **THEN** the stored file does not contain the image in plaintext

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

#### Scenario: Todoist request in transit
- **WHEN** a user submits a goal or progress entry, with or without images, of any size up to the request limit
- **THEN** neither the web server nor the application writes the request body to disk in plaintext

#### Scenario: Response in transit
- **WHEN** a Todoist or Metrics page, a Todoist image, or a File Store file of at most 16 MiB is sent to a slow client
- **THEN** the web server does not write the response to disk in plaintext

#### Scenario: Backup
- **WHEN** a backup is taken
- **THEN** the backup's Todoist, Metrics, Tubio and File Store metadata files, its Todoist images, its File Store files of at most 16 MiB and its File Store thumbnails are encrypted, they restore in place, and the backup also contains the passphrase-wrapped keyring

#### Scenario: Tubio download in progress
- **WHEN** a user downloads a YouTube track and its progress is tracked
- **THEN** neither the progress URL nor the stored progress record contains the video ID or title

#### Scenario: Tubio logs
- **WHEN** Tubio logs an event about a track
- **THEN** the event identifies the track without its title, source URL or YouTube video ID

#### Scenario: File Store logs
- **WHEN** a user uploads, downloads, previews, renames, moves or deletes a file or folder, through the web or the file sync API
- **THEN** no log event, including the request's own start and completion events, contains the file or folder name or path

### Requirement: Tampering is detected
Reading a file in an encrypted store SHALL fail if its contents were modified, or if it was copied from another path or another user. Such a file SHALL NOT be served or overwritten, and the failure SHALL be logged.

#### Scenario: File swapped between users
- **WHEN** one user's encrypted Metrics file is copied over another user's
- **THEN** loading it fails with an integrity error and nothing is shown or written

#### Scenario: Goal image swapped
- **WHEN** one encrypted Todoist image file is copied over another, of the same user or of another user
- **THEN** requesting it fails with an integrity error and no image is served
