# Spec Delta

## MODIFIED Requirements

### Requirement: Server starts locked
After the production key-holding service starts, including after a host reboot, the server SHALL be locked until an admin unlocks it.

#### Scenario: Host reboot
- **WHEN** the host reboots
- **THEN** encrypted data is locked until an admin enters the passphrase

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
