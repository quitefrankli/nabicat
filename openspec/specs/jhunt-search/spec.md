# jhunt-search Specification

## Purpose
The JHunt panel lets the administrator edit JHunt job-search criteria, start manual searches, and follow or cancel running searches through a server-side bridge to a local JHunt review API.

## Requirements

### Requirement: Admin-only access through a private bridge
The panel and its API SHALL be available only to administrators. Mutations SHALL require CSRF verification. The bridge SHALL connect only to a plain-HTTP loopback JHunt API configured for the active server mode, SHALL keep JHunt credentials server-side, and SHALL mark every bridge response as private and not cacheable.

#### Scenario: Non-admin is rejected
- **WHEN** an anonymous or non-admin user calls a JHunt panel API
- **THEN** the request is rejected and the rejection is logged

#### Scenario: Non-loopback connection is refused
- **WHEN** the configured JHunt base URL is not a plain-HTTP loopback address with a port and no path, query or credentials
- **THEN** the bridge reports the connection as unavailable and sends no request

#### Scenario: Token never reaches the browser
- **WHEN** the panel loads or performs any command
- **THEN** no response contains the JHunt API token

### Requirement: Single shared search configuration
The search criteria SHALL be a single configuration shared by administrators; no per-user isolation is provided.

#### Scenario: Two admin sessions see the same criteria
- **WHEN** one admin session saves criteria
- **THEN** another admin session receives that revision as the saved criteria

### Requirement: Criteria and search commands are validated and bound to the connection
Save-criteria and search-now commands SHALL carry the criteria text, the expected criteria revision, the expected store ID, a request key, and the expected connection generation. Criteria text SHALL be non-blank and at most 20,000 characters. The bridge SHALL reject a command whose connection generation no longer matches, and SHALL forward the expected store ID so JHunt can reject a command meant for a different store.

#### Scenario: Oversized criteria are rejected
- **WHEN** a command carries criteria text longer than 20,000 characters
- **THEN** the request is rejected with 400 and nothing is forwarded to JHunt

#### Scenario: Connection changed since the page loaded
- **WHEN** a command carries a connection generation that differs from the current connection
- **THEN** the request is rejected with 409 and the user is asked to refresh before sending

#### Scenario: Search now saves the displayed text
- **WHEN** the user presses Search now
- **THEN** the displayed criteria are saved and the search is accepted as one atomic command

#### Scenario: No sources configured
- **WHEN** JHunt reports no search sources
- **THEN** Search now is disabled

### Requirement: Drafts survive live updates and conflicts
Live inbox updates SHALL preserve the user's criteria draft and input focus. Drafts SHALL persist for the browser tab per JHunt store. When the saved criteria change elsewhere, the panel SHALL keep the draft, offer a comparison with the latest saved revision, and require the user to either keep the draft on top of the latest revision or reload the saved criteria before saving or searching.

#### Scenario: Saved criteria changed in another session
- **WHEN** the saved criteria revision differs from the revision the draft was based on
- **THEN** the draft is preserved, a comparison is offered, and save and search stay disabled until the user chooses to reuse the latest revision or reload

#### Scenario: Live update while typing
- **WHEN** an inbox update arrives while the criteria field has focus
- **THEN** the field keeps its text and focus

### Requirement: Lost responses are reconciled, never replayed
The panel SHALL persist each search command's request key in the current browser tab until its outcome is known. After a lost response it SHALL look up the durable command receipt by request key, SHALL NOT resend the command automatically, and SHALL offer an explicit retry that reuses the same request key so the retry is idempotent.

#### Scenario: Receipt found after a lost response
- **WHEN** a command's response is lost and JHunt has a receipt for its request key
- **THEN** the panel applies the receipt's outcome without resending the command

#### Scenario: No receipt found
- **WHEN** no receipt exists for the pending request key
- **THEN** the panel offers an explicit retry of the same command with the same request key

### Requirement: Searches in progress
Manual and scheduled searches SHALL share one Searches in progress list. Each entry SHALL show its origin (manual or automatic), per-source stages, query and page progress, and ingestion counts.

#### Scenario: Scheduled search appears alongside manual ones
- **WHEN** a scheduled search is running
- **THEN** it is listed as an automatic search in the same list as manual searches

### Requirement: Cancelling a search
Cancelling SHALL be addressed to a specific search request with the expected store ID and connection generation. A cancelled search SHALL be terminal: it stops that request, including its retries and query generation, while jobs already ingested and independent downstream work are retained. Cancelling SHALL NOT disable future scheduled searches.

#### Scenario: Cancel a running search
- **WHEN** the admin cancels a running search
- **THEN** the search ends in the cancelled state, its ingested jobs remain, and the panel says so

#### Scenario: Scheduled searches continue after a cancel
- **WHEN** an automatic search has been cancelled
- **THEN** later scheduled searches still run
