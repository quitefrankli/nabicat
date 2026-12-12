# Spec Delta

## MODIFIED Requirements

### Requirement: External apps under their own prefix
Each external app SHALL be served under its own URL prefix on the nabicat host, with every one of its pages and assets under that prefix. Links, forms and asset references inside an external app SHALL resolve under its prefix. The INfer app SHALL be mounted at `/infer` and the JHunt app at `/jhunt`.

#### Scenario: Opening the INfer page
- **WHEN** a visitor opens `/infer/`
- **THEN** the INfer landing page is shown and its stylesheets and scripts load from URLs under `/infer/`

#### Scenario: Navigating within an external app
- **WHEN** a visitor on `/infer/` picks a different section variant in the INfer switcher
- **THEN** the page reloads at `/infer/` with the chosen variant shown

#### Scenario: Opening JHunt as the admin
- **WHEN** the admin opens `/jhunt/`
- **THEN** JHunt's inbox is shown and its stylesheets and scripts load from URLs under `/jhunt/`

## REMOVED Requirements

### Requirement: Public access to external apps
**Reason**: Access is now chosen per app; see "Per-app access to external apps".
**Migration**: INfer stays public under the new requirement.

## ADDED Requirements

### Requirement: Per-app access to external apps
Each external app SHALL be either public or admin-only. A public app SHALL be reachable without logging in to nabicat. Every route of an admin-only app SHALL require a logged-in admin, using nabicat's admin gate. INfer SHALL be public and JHunt SHALL be admin-only.

#### Scenario: Anonymous visitor to a public app
- **WHEN** a visitor who is not logged in opens `/infer/`
- **THEN** the INfer page is shown rather than a login redirect

#### Scenario: Anonymous visitor to an admin-only app
- **WHEN** a visitor who is not logged in opens `/jhunt/`
- **THEN** they are sent to log in and no JHunt page is shown

#### Scenario: Logged-in non-admin
- **WHEN** a logged-in user who is not an admin opens `/jhunt/`
- **THEN** access is denied

### Requirement: State-changing external apps
Only admin-only external apps SHALL have state-changing routes. Such an app SHALL protect those routes against cross-site requests itself, and nabicat SHALL exempt its blueprint from nabicat's own CSRF token check. The app SHALL record its own state changes; nabicat's request logs still name the app.

#### Scenario: Cross-site write is refused
- **WHEN** a logged-in admin's browser sends a POST to a JHunt route without JHunt's request header
- **THEN** the request is refused and nothing changes

#### Scenario: JHunt's own write succeeds
- **WHEN** JHunt's page sends a POST with its request header
- **THEN** the request succeeds without a nabicat CSRF token
