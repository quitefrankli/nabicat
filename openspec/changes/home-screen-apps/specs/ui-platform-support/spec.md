# Spec Delta

## ADDED Requirements

### Requirement: Home screen apps
NabiCat, File Store, Metrics, Todoist and Tubio SHALL each be installable to a phone's home screen with their own name and a distinct icon, and SHALL open without browser controls, including while signing in. An installed subapp SHALL open at its own start page. Other pages, when added, SHALL use the NabiCat icon and open at the page they were added from.

#### Scenario: Subapp added to the home screen
- **WHEN** a logged-in user adds a Tubio page to their home screen
- **THEN** it is named Tubio, shows the Tubio icon and opens Tubio's start page

#### Scenario: Session expired
- **WHEN** a user opens an installed subapp after their session has expired
- **THEN** they sign in inside the installed app and return to that subapp

#### Scenario: App launcher added to the home screen
- **WHEN** a user adds `/apps` to their home screen
- **THEN** it is named NabiCat, shows the NabiCat icon and opens `/apps`
