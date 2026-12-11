## MODIFIED Requirements

### Requirement: Backup
The backup job SHALL back up the core data and the data of every subapp into a new backup directory. If the backup fails, it SHALL email the alert address with the error and end in failure. When it fails because encrypted data is locked, the email SHALL say to unlock the server and rerun the backup.

#### Scenario: Weekly backup
- **WHEN** the backup job runs
- **THEN** a new backup directory contains the core data and every registered subapp's data

#### Scenario: Backup while locked
- **WHEN** the backup job runs while encrypted data is locked
- **THEN** a failure alert email saying to unlock and rerun is sent, and the job ends in failure
