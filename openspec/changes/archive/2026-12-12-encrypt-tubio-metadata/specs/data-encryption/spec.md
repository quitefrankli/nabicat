## MODIFIED Requirements

### Requirement: Data stores are classified as encrypted or unencrypted
Every data store SHALL be classified as encrypted or unencrypted. Todoist goals, Metrics data and Tubio metadata (track titles, source URLs, YouTube video IDs, playlists and playback trims) SHALL be encrypted. All other stored data, including Tubio audio files and thumbnails, SHALL be unencrypted.

#### Scenario: Encrypted store on disk
- **WHEN** a user saves a Todoist goal, a Metrics entry or a Tubio playlist
- **THEN** the file holding it contains no plaintext of the saved data

#### Scenario: Unencrypted store on disk
- **WHEN** a user changes Loft, File Store or account data, or Tubio audio or thumbnails are stored
- **THEN** it is stored unencrypted, as before

### Requirement: Encrypted data is never persisted in plaintext
Encrypted data SHALL be written to disk or to Redis only in encrypted form, including in backups and in cached API responses. Logs SHALL NOT contain encrypted data, except that the error detail of a failed YouTube download may name the video.

#### Scenario: Todoist API replay cache
- **WHEN** a Todoist goals API mutation with an idempotency key is cached for replay
- **THEN** the cached response body is stored encrypted, and a replay returns the original response

#### Scenario: Backup
- **WHEN** a backup is taken
- **THEN** the backup's Todoist, Metrics and Tubio metadata files are encrypted, they restore in place, and the backup also contains the passphrase-wrapped keyring

#### Scenario: Tubio download in progress
- **WHEN** a user downloads a YouTube track and its progress is tracked
- **THEN** neither the progress URL nor the stored progress record contains the video ID or title

#### Scenario: Tubio logs
- **WHEN** Tubio logs an event about a track
- **THEN** the event identifies the track without its title, source URL or YouTube video ID

### Requirement: Admin unlock and lock
An admin SHALL be able to unlock from an admin-only web page or the server command line, and to lock from the web page. A wrong passphrase SHALL be rejected. Unlock attempts SHALL be rate-limited. Every unlock, rejected attempt and lock SHALL be logged without the passphrase.

#### Scenario: Correct passphrase
- **WHEN** an admin submits the correct passphrase
- **THEN** the server is unlocked and Todoist, Metrics and Tubio work for all users

#### Scenario: Wrong passphrase
- **WHEN** an admin submits a wrong passphrase
- **THEN** the server stays locked and a rejected attempt is logged

#### Scenario: Non-admin
- **WHEN** a non-admin opens the unlock page or submits to it
- **THEN** the request is refused

#### Scenario: Manual lock
- **WHEN** an admin locks the server
- **THEN** subsequent Todoist, Metrics and Tubio requests behave as locked

### Requirement: Locked mode is limited to encrypted data
While locked, Todoist, Metrics and Tubio pages SHALL show a locked page with HTTP 503. Tubio's in-page requests SHALL return HTTP 503 with an error message, and the Todoist goals API SHALL return HTTP 503 with error code `encrypted_data_locked`. No encrypted data SHALL be read or written. Admins SHALL see a link to the unlock page. Account deletion SHALL be refused, without deleting any data, and a backup SHALL fail. All other features SHALL keep working.

#### Scenario: Locked Todoist page
- **WHEN** a user opens Todoist while locked
- **THEN** they see the locked page with status 503 and no data changes

#### Scenario: Locked Tubio request
- **WHEN** the Tubio page makes a request, such as creating a playlist, while locked
- **THEN** it receives 503 with an error message and no data changes

#### Scenario: Locked API
- **WHEN** an API client calls the Todoist goals API while locked
- **THEN** it receives 503 with error code `encrypted_data_locked`

#### Scenario: Account deletion while locked
- **WHEN** a user tries to delete their account while locked
- **THEN** the deletion is refused, the refusal is logged, and none of their data is deleted

#### Scenario: Unencrypted features while locked
- **WHEN** the server is locked
- **THEN** Loft, File Store, login, the health endpoint and scheduled jobs other than the backup work normally
