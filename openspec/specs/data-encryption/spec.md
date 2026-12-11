# data-encryption Specification

## Purpose

Keeps sensitive user data encrypted at rest under a key that exists only in memory after an admin unlocks the server with a passphrase they remember, so copies of the disk or backups do not reveal it.

## Requirements

### Requirement: Data stores are classified as encrypted or unencrypted
Every data store SHALL be classified as encrypted or unencrypted. Todoist goals and Metrics data SHALL be encrypted. All other stored data SHALL be unencrypted.

#### Scenario: Encrypted store on disk
- **WHEN** a user saves a Todoist goal or a Metrics entry
- **THEN** the file holding it contains no plaintext of the saved data

#### Scenario: Unencrypted store on disk
- **WHEN** a user changes Tubio, Loft, File Store or account data
- **THEN** it is stored unencrypted, as before

### Requirement: Encrypted data is never persisted in plaintext
Encrypted data SHALL be written to disk or to Redis only in encrypted form, including in backups and in cached API responses. Logs SHALL NOT contain encrypted data.

#### Scenario: Todoist API replay cache
- **WHEN** a Todoist goals API mutation with an idempotency key is cached for replay
- **THEN** the cached response body is stored encrypted, and a replay returns the original response

#### Scenario: Backup
- **WHEN** a backup is taken
- **THEN** the backup's Todoist and Metrics files are encrypted and the backup also contains the passphrase-wrapped keyring

### Requirement: Tampering is detected
Reading a file in an encrypted store SHALL fail if its contents were modified, or if it was copied from another path or another user. Such a file SHALL NOT be served or overwritten, and the failure SHALL be logged.

#### Scenario: File swapped between users
- **WHEN** one user's encrypted Metrics file is copied over another user's
- **THEN** loading it fails with an integrity error and nothing is shown or written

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
After the key-holding service starts, including after a host reboot, the server SHALL be locked until an admin unlocks it.

#### Scenario: Host reboot
- **WHEN** the host reboots
- **THEN** encrypted data is locked until an admin enters the passphrase

### Requirement: Admin unlock and lock
An admin SHALL be able to unlock from an admin-only web page or the server command line, and to lock from the web page. A wrong passphrase SHALL be rejected. Unlock attempts SHALL be rate-limited. Every unlock, rejected attempt and lock SHALL be logged without the passphrase.

#### Scenario: Correct passphrase
- **WHEN** an admin submits the correct passphrase
- **THEN** the server is unlocked and Todoist and Metrics work for all users

#### Scenario: Wrong passphrase
- **WHEN** an admin submits a wrong passphrase
- **THEN** the server stays locked and a rejected attempt is logged

#### Scenario: Non-admin
- **WHEN** a non-admin opens the unlock page or submits to it
- **THEN** the request is refused

#### Scenario: Manual lock
- **WHEN** an admin locks the server
- **THEN** subsequent Todoist and Metrics requests behave as locked

### Requirement: Locked mode is limited to encrypted data
While locked, Todoist and Metrics pages SHALL show a locked page with HTTP 503, and the Todoist goals API SHALL return HTTP 503 with error code `encrypted_data_locked`. No encrypted data SHALL be read or written. Admins SHALL see a link to the unlock page. All other features SHALL keep working.

#### Scenario: Locked Todoist page
- **WHEN** a user opens Todoist while locked
- **THEN** they see the locked page with status 503 and no data changes

#### Scenario: Locked API
- **WHEN** an API client calls the Todoist goals API while locked
- **THEN** it receives 503 with error code `encrypted_data_locked`

#### Scenario: Unencrypted features while locked
- **WHEN** the server is locked
- **THEN** Tubio, Loft, File Store, login, the health endpoint, backups and other scheduled jobs work normally

### Requirement: Existing encrypted data is migrated
A registered maintenance job SHALL encrypt existing plaintext files in encrypted stores. A dry run SHALL report how many files it would encrypt. Applying it SHALL require the server to be unlocked, SHALL leave already-encrypted files unchanged, and SHALL be idempotent.

#### Scenario: Apply while locked
- **WHEN** an admin applies the migration job while the server is locked
- **THEN** the job fails without changing any file

#### Scenario: Apply twice
- **WHEN** the migration job is applied twice while unlocked
- **THEN** the first run encrypts every plaintext file in encrypted stores and the second reports nothing to do

### Requirement: Debug data uses its own keyring
The debug server SHALL use a keyring and lock state separate from production, unlocked with its own passphrase.

#### Scenario: Debug server beside production
- **WHEN** the debug server runs on the production host
- **THEN** unlocking or locking it does not change production's lock state
