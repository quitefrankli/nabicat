# deployment Specification

## Purpose
How commits reach production: which events deploy, how deployments are serialized and verified, how failed deployments recover, and how the running version is reported.

## Requirements

### Requirement: Deployment triggers
A push to `main` SHALL deploy only after linting and the test suite pass in CI. A push of a tag named `deploy-now/<anything>` SHALL deploy without waiting for tests, but only if the tag points at the current tip of `main`. No other tag SHALL trigger a deployment. Manual deployment SHALL also be possible through the admin update API.

#### Scenario: Tests fail on main
- **WHEN** a commit pushed to `main` fails CI tests
- **THEN** it is not deployed

#### Scenario: Ordinary tag pushed
- **WHEN** a tag not under `deploy-now/` is pushed
- **THEN** no deployment runs

#### Scenario: Urgent deployment
- **WHEN** a `deploy-now/` tag is pushed on the current tip of `main`
- **THEN** that commit is deployed without waiting for the test job

### Requirement: Serialized deployments of the latest commit only
Deployments SHALL run one at a time, both in CI and on the server. A deployment SHALL be skipped when `main` has advanced beyond its commit or when its commit is already live.

#### Scenario: Superseded commit
- **WHEN** a deployment job starts for a commit that is no longer the tip of `main`
- **THEN** it skips the deployment and succeeds

#### Scenario: Commit already live
- **WHEN** the public health endpoint already reports the commit being deployed
- **THEN** the deployment is skipped

### Requirement: Verified deployment with rollback
Before replacing the live service, the server SHALL start the candidate on a separate canary port and require its health endpoint to report the candidate commit. After switching, the production health endpoint SHALL report the candidate commit, and CI SHALL wait until the public health endpoint does. If any step fails, the server SHALL restore the previous commit, its locked dependencies and its service and timer units, and verify that the previous commit is healthy again.

#### Scenario: Canary fails
- **WHEN** the candidate does not report healthy on the canary port
- **THEN** the live service is not replaced and the deployment fails

#### Scenario: Production health check fails after the switch
- **WHEN** the switched service does not report the candidate commit as healthy
- **THEN** the previous commit is restored and its health is verified

### Requirement: Version reporting
The health endpoint SHALL report the deployed commit. The site SHALL display the nearest ancestor Git tag of the deployed commit, falling back to the commit SHA when no tag is reachable. Static asset cache keys SHALL always use the deployed commit.

#### Scenario: Commit after a tag
- **WHEN** the deployed commit is a descendant of tag `v1.2`
- **THEN** the site shows `v1.2` and static asset URLs use the deployed commit as their cache key

### Requirement: Automatic yt-dlp updates
A scheduled CI workflow SHALL check daily for a newer stable yt-dlp release. When there is one, it SHALL validate the updater, update the requirement and lockfile, run the test suite, and commit the update to `main`. The update commit SHALL NOT deploy by itself.

#### Scenario: New yt-dlp release
- **WHEN** a newer stable yt-dlp is published and the tests pass with it
- **THEN** the updated requirement and lockfile are committed to `main` and await a normal deployment

### Requirement: Deployments keep encrypted data unlocked
A deployment SHALL NOT restart the key-holding service unless the deployment changes that service's code or unit, so a routine deployment or rollback leaves the server's lock state unchanged. A deployment that does restart it SHALL log that the server is locked and needs unlocking.

#### Scenario: Routine deployment
- **WHEN** a deployment that does not change the key-holding service completes while the server is unlocked
- **THEN** the server is still unlocked

#### Scenario: Key-holding service changed
- **WHEN** a deployment changes the key-holding service
- **THEN** the service is restarted, the server is locked, and the deployment logs that an unlock is required

### Requirement: Services run without administrative privileges
The web app, the key-holding service and scheduled jobs SHALL run as a dedicated unprivileged user that can read but not modify the deployed code and its configuration, and SHALL hold no general administrative rights. The only privileged action they SHALL be able to take is starting a deployment of the configured repository, which then runs as the deploy account.

#### Scenario: Web app compromised
- **WHEN** an attacker gains code execution in the web app
- **THEN** they cannot modify the deployed code, read the deploy account's files, or run commands as root

#### Scenario: Deployment requested through the admin API
- **WHEN** an admin requests a deployment through the update API
- **THEN** the web app starts the deployment without using sudo, and the deployment runs as the deploy account
