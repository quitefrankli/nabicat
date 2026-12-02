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
