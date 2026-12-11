# Spec Delta

## ADDED Requirements

### Requirement: Deployments keep encrypted data unlocked
A deployment SHALL NOT restart the key-holding service unless the deployment changes that service's code or unit, so a routine deployment or rollback leaves the server's lock state unchanged. A deployment that does restart it SHALL log that the server is locked and needs unlocking.

#### Scenario: Routine deployment
- **WHEN** a deployment that does not change the key-holding service completes while the server is unlocked
- **THEN** the server is still unlocked

#### Scenario: Key-holding service changed
- **WHEN** a deployment changes the key-holding service
- **THEN** the service is restarted, the server is locked, and the deployment logs that an unlock is required
