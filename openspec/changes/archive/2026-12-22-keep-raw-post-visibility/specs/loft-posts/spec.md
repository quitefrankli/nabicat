# Spec Delta

## ADDED Requirements

### Requirement: Replacing a raw post
Uploading a raw post that already exists SHALL replace all of its files. The post SHALL keep its current visibility unless the upload gives one. A rejected upload SHALL leave the existing post unchanged.

#### Scenario: New version of a restricted post
- **WHEN** an admin uploads a new version of a restricted post without giving a visibility
- **THEN** the post stays restricted and only the new version's files remain

#### Scenario: Rejected new version
- **WHEN** an uploaded new version of a post is rejected
- **THEN** the existing post is still shown as before
