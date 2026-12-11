# scheduled-jobs Specification

## Purpose
Recurring host-local jobs that keep production data backed up and Tubio downloads working, run on a fixed schedule in the server's local timezone.

## Requirements

### Requirement: Job schedule
The server SHALL run these jobs on persistent schedules in its local timezone, so a run missed while the host was down happens once it is back:
- backup, weekly on Sunday at 00:00;
- YouTube cookie keepalive, daily at 04:00;
- Tubio download health check, daily at 04:10.

#### Scenario: Host down at the scheduled time
- **WHEN** the host is off at a job's scheduled time
- **THEN** the job runs once the host is back up

### Requirement: Jobs never run during a deployment
A scheduled job SHALL take the same lock as deployments, so a job that becomes due during a deployment waits for it to finish instead of running against a changing checkout. Every job SHALL be bounded by the configured timeout.

#### Scenario: Job due mid-deployment
- **WHEN** a job becomes due while a deployment holds the lock
- **THEN** the job starts only after the deployment releases the lock

### Requirement: Backup
The backup job SHALL back up the core data and the data of every subapp into a new backup directory. If the backup fails, it SHALL email the alert address with the error and end in failure. When it fails because encrypted data is locked, the email SHALL say to unlock the server and rerun the backup.

#### Scenario: Weekly backup
- **WHEN** the backup job runs
- **THEN** a new backup directory contains the core data and every registered subapp's data

#### Scenario: Backup while locked
- **WHEN** the backup job runs while encrypted data is locked
- **THEN** a failure alert email saying to unlock and rerun is sent, and the job ends in failure

### Requirement: Download health check alerts
The download health check SHALL download a configured test video's audio and email the alert address the result, whether it passed or failed. A missing or empty download SHALL count as a failure.

#### Scenario: Download fails
- **WHEN** the test download fails or produces an empty file
- **THEN** a failure alert email is sent and the job ends in failure

#### Scenario: Download succeeds
- **WHEN** the test download produces a non-empty file
- **THEN** a success email with the file size is sent

### Requirement: Job outcomes are logged
Every job run SHALL log its start and its completion or failure with the job's ID. A failed job SHALL exit with a failure status.

#### Scenario: Job raises an error
- **WHEN** a job fails
- **THEN** a failure event with the job ID and error type is logged and the run exits unsuccessfully
