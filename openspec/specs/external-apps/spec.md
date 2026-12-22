# external-apps Specification

## Purpose
Serves web apps that are maintained in separate repositories under nabicat URL prefixes. Each app keeps full control of its own UI, while nabicat controls hosting, deployment and request handling.

## Requirements

### Requirement: External apps under their own prefix
Each installed external app SHALL be served under its own URL prefix on the nabicat host, with every one of its pages and assets under that prefix. Links, forms and asset references inside an external app SHALL resolve under its prefix. The INfer app SHALL be mounted at `/infer` whenever it is installed.

#### Scenario: Opening the INfer page
- **WHEN** INfer is installed and a visitor opens `/infer/`
- **THEN** the INfer landing page is shown and its stylesheets and scripts load from URLs under `/infer/`

#### Scenario: Navigating within an external app
- **WHEN** a visitor on `/infer/` picks a different section variant in the INfer switcher
- **THEN** the page reloads at `/infer/` with the chosen variant shown

### Requirement: External apps own their UI
Pages served by an external app SHALL contain only the app's own markup, styles and scripts. They SHALL NOT include nabicat's navbar, footer, flash messages, theme, stylesheets or scripts.

#### Scenario: No nabicat UI around an external page
- **WHEN** a visitor opens `/infer/`
- **THEN** the response contains no nabicat navbar or other nabicat markup, and references no nabicat stylesheet or script

### Requirement: Public access to external apps
External apps SHALL be reachable without logging in to nabicat.

#### Scenario: Anonymous visitor
- **WHEN** a visitor who is not logged in opens `/infer/`
- **THEN** the INfer page is shown rather than a login redirect

### Requirement: Site-wide request handling applies to external apps
Requests to external apps SHALL get the same site-wide handling as nabicat's own pages: scanner filtering, rate limiting and request logging. Request logs SHALL name the external app as the owning app.

#### Scenario: Request logged for an external app
- **WHEN** a visitor opens `/infer/`
- **THEN** the request's start and completion events are logged with `infer` as the app

### Requirement: Versions pinned by nabicat deployments
The version of an external app in production SHALL change only when a nabicat deployment ships a commit that pins a new version. Changes pushed to an external app's own repository SHALL NOT reach production by themselves.

#### Scenario: Push to the external app's repository
- **WHEN** a new commit is pushed to the INfer repository and nabicat is not redeployed with an updated pin
- **THEN** production keeps serving the previously pinned INfer version

### Requirement: External apps are optional
nabicat SHALL install, start and serve its own pages with any subset of its external apps installed, including none. An external app that is not installed SHALL be skipped at startup, and the skip SHALL be logged with the app's package and prefix.

#### Scenario: External app not installed
- **WHEN** nabicat starts without the INfer package installed
- **THEN** startup succeeds, an `external_app.skipped` event names `infer` and `/infer`, `/infer/` returns 404, and nabicat's own pages are served as usual
