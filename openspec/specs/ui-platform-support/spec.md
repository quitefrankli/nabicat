# ui-platform-support Specification

## Purpose
The browsers, devices and input methods every NabiCat page must work on, so that each subapp is usable on desktop, tablet and phone.

## Requirements

### Requirement: Supported browsers and devices
Every page SHALL work in current Chrome, Firefox and Safari, including iOS Safari, on desktop, tablet and phone. Features without support in one of these browsers SHALL have a working fallback.

#### Scenario: Page opened in iOS Safari
- **WHEN** any page is opened in iOS Safari
- **THEN** it renders and its controls work as they do in desktop Chrome

### Requirement: Narrow screens
Every page SHALL be usable at a viewport width of 375px without horizontal scrolling of the page itself, and SHALL respect device safe-area insets and the browser's dynamic toolbars.

#### Scenario: Phone-width viewport
- **WHEN** a page is shown at 375px wide
- **THEN** its content and controls fit the width and no control is hidden under a notch or the browser toolbar

### Requirement: Touch input
Interactive controls SHALL have touch targets of about 40px or larger. No critical control SHALL be reachable only by hovering. Fixed bottom controls SHALL remain usable while the on-screen keyboard is open.

#### Scenario: Hover-revealed control on a touch device
- **WHEN** a page is used on a device without hover
- **THEN** every critical action is reachable without hovering

#### Scenario: Keyboard open
- **WHEN** the on-screen keyboard is open on a phone
- **THEN** fixed bottom controls stay visible and operable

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
