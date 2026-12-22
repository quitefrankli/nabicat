# Spec Delta

## MODIFIED Requirements

### Requirement: External apps under their own prefix
Each installed external app SHALL be served under its own URL prefix on the nabicat host, with every one of its pages and assets under that prefix. Links, forms and asset references inside an external app SHALL resolve under its prefix. The INfer app SHALL be mounted at `/infer` whenever it is installed.

#### Scenario: Opening the INfer page
- **WHEN** INfer is installed and a visitor opens `/infer/`
- **THEN** the INfer landing page is shown and its stylesheets and scripts load from URLs under `/infer/`

#### Scenario: Navigating within an external app
- **WHEN** a visitor on `/infer/` picks a different section variant in the INfer switcher
- **THEN** the page reloads at `/infer/` with the chosen variant shown

## ADDED Requirements

### Requirement: External apps are optional
nabicat SHALL install, start and serve its own pages with any subset of its external apps installed, including none. An external app that is not installed SHALL be skipped at startup, and the skip SHALL be logged with the app's package and prefix.

#### Scenario: External app not installed
- **WHEN** nabicat starts without the INfer package installed
- **THEN** startup succeeds, an `external_app.skipped` event names `infer` and `/infer`, `/infer/` returns 404, and nabicat's own pages are served as usual
