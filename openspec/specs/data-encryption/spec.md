# data-encryption Specification

## Purpose

Keeps sensitive user data encrypted at rest under a key that exists only in memory after an admin unlocks the server with a passphrase they remember, so copies of the disk or backups do not reveal it.

## Requirements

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

### Requirement: Plaintext files in encrypted stores are not read
A file in a encrypted store that is not in the encrypted format SHALL be rejected like a tampered file, except by the migration job.

#### Scenario: Unmigrated file
- **WHEN** a user opens Todoist while their goals file is still plaintext
- **THEN** the request fails without showing or modifying the file

### Requirement: Admin passphrase protects the data key
Encrypted data SHALL be encrypted with a random data key, stored only wrapped by a key derived from the admin's passphrase with a memory-hard KDF. The passphrase SHALL never be stored, logged or sent anywhere except to the key-holding service.

#### Scenario: Disk copy without passphrase
- **WHEN** someone has a full copy of the data directory but not the passphrase
- **THEN** they cannot decrypt any encrypted data

### Requirement: Passphrase is managed on the server
A server command SHALL initialise the keyring with a new passphrase, refusing if a keyring already exists. It SHALL also change the passphrase given the current one, without re-encrypting data. Both outcomes SHALL be logged.

#### Scenario: Change passphrase
- **WHEN** the admin changes the passphrase, giving the correct current passphrase
- **THEN** the new passphrase unlocks the server, the old one no longer does, and existing encrypted data remains readable

#### Scenario: Second initialisation
- **WHEN** the initialise command runs while a keyring exists
- **THEN** it refuses and the existing keyring is unchanged

### Requirement: Server starts locked
After the production key-holding service starts, including after a host reboot, the server SHALL be locked until an admin unlocks it.

#### Scenario: Host reboot
- **WHEN** the host reboots
- **THEN** encrypted data is locked until an admin enters the passphrase

### Requirement: Admin unlock and lock
An admin SHALL be able to unlock from an admin-only web page or the server command line, and to lock from the web page. A wrong passphrase SHALL be rejected. Unlock attempts SHALL be rate-limited. Every unlock, rejected attempt and lock SHALL be logged without the passphrase.

#### Scenario: Correct passphrase
- **WHEN** an admin submits the correct passphrase
- **THEN** the server is unlocked and Todoist, Metrics, Tubio and File Store work for all users

#### Scenario: Wrong passphrase
- **WHEN** an admin submits a wrong passphrase
- **THEN** the server stays locked and a rejected attempt is logged

#### Scenario: Non-admin
- **WHEN** a non-admin opens the unlock page or submits to it
- **THEN** the request is refused

#### Scenario: Manual lock
- **WHEN** an admin locks the server
- **THEN** subsequent Todoist, Metrics, Tubio and File Store requests behave as locked

### Requirement: Locked mode is limited to encrypted data
While locked, Todoist, Metrics, Tubio and File Store pages SHALL show a locked page with HTTP 503. Tubio's and File Store's in-page requests and the file sync API SHALL return HTTP 503, and the Todoist goals API SHALL return HTTP 503 with error code `encrypted_data_locked`. No encrypted data SHALL be read or written. Admins SHALL see a link to the unlock page. All other features SHALL keep working, except operations that need the key.

#### Scenario: Locked Todoist page
- **WHEN** a user opens Todoist while locked
- **THEN** they see the locked page with status 503 and no data changes

#### Scenario: Locked Tubio request
- **WHEN** the Tubio page makes a request, such as creating a playlist, while locked
- **THEN** it receives 503 with an error message and no data changes

#### Scenario: Locked File Store request
- **WHEN** a user uploads a file from the File Store page while locked
- **THEN** it receives 503 with an error message and no data changes

#### Scenario: Locked file sync API
- **WHEN** an API client pushes, pulls, deletes or lists files while locked
- **THEN** it receives 503 and no data changes

#### Scenario: Locked API
- **WHEN** an API client calls the Todoist goals API while locked
- **THEN** it receives 503 with error code `encrypted_data_locked`

#### Scenario: Unencrypted features while locked
- **WHEN** the server is locked
- **THEN** Loft, login, the health endpoint and scheduled jobs other than the backup work normally

### Requirement: Operations that need the key fail while locked
While locked, account deletion SHALL be refused without deleting any data, and a backup SHALL fail.

#### Scenario: Account deletion while locked
- **WHEN** a user tries to delete their account while locked
- **THEN** the deletion is refused, the refusal is logged, and none of their data is deleted

#### Scenario: Backup while locked
- **WHEN** a backup is taken while locked
- **THEN** the backup fails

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

### Requirement: Debug data uses its own keyring
The debug server SHALL use a keyring and lock state separate from production. It SHALL create its keyring if there is none and unlock itself at startup, using a fixed passphrase that is not secret and that SHALL never be used for production data. A debug keyring created with another passphrase SHALL be left unchanged and stay locked until an admin unlocks it.

#### Scenario: Debug server beside production
- **WHEN** the debug server runs on the production host
- **THEN** unlocking or locking it does not change production's lock state

#### Scenario: First debug start
- **WHEN** the debug server starts with no debug keyring
- **THEN** Todoist, Metrics, Tubio and File Store work without anyone entering a passphrase

#### Scenario: Debug keyring with its own passphrase
- **WHEN** the debug server starts with a debug keyring created with another passphrase
- **THEN** the keyring is unchanged and encrypted data stays locked until an admin enters that passphrase
