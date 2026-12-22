# site-navigation Specification

## Purpose

Defines NabiCat's entry points: the public front page visitors land on, the app launcher, and where account actions and refused access lead, so every app stays reachable and shareable.

## Requirements

### Requirement: Public front page
The site root SHALL show Loft's front page: the home collage with its contents card. It SHALL contain no links to apps, for every viewer; its only links lead to Loft posts and topics, and to creating a post, which takes anonymous visitors through creating an account or signing in first.

#### Scenario: Visitor opens the site
- **WHEN** an anonymous visitor opens `/`
- **THEN** they see the home collage and contents card, and the page links to no app

#### Scenario: Logged-in admin opens the site
- **WHEN** a logged-in admin opens `/`
- **THEN** the page still links to no app

### Requirement: App launcher
`/apps` SHALL list the apps the viewer can use, grouped as public, private and, for admins only, admin apps. It SHALL show the build version and the browser cache controls. Logged-out viewers SHALL be offered login; logged-in viewers SHALL be offered logout, revoking connected-assistant access and account deletion.

#### Scenario: Anonymous viewer opens the launcher
- **WHEN** an anonymous viewer opens `/apps`
- **THEN** the public and private apps are listed, admin apps are not, and a login link is shown

#### Scenario: Admin opens the launcher
- **WHEN** a logged-in admin opens `/apps`
- **THEN** the admin apps are listed too, with logout and account actions

### Requirement: Shareable app addresses
Every app SHALL keep its own address. Opening an app that needs login while logged out SHALL lead to the login page and, after logging in, back to that app.

#### Scenario: Friend opens a shared app link
- **WHEN** a logged-out user opens a shared `/tubio` link and logs in
- **THEN** they land on `/tubio`

### Requirement: Separate sign-in and create-account pages
Signing in and creating an account SHALL be separate pages that link to each other and keep the return address. Both SHALL let the user reveal the password they typed. The create-account page SHALL state which characters are allowed and that a password cannot be reset by email.

#### Scenario: Newcomer reaches the sign-in page
- **WHEN** a visitor sent to sign in by a shared app link follows "Create an account" and registers
- **THEN** they land on that app

### Requirement: Rejected registration
A rejected registration SHALL stay on the create-account page with the reason shown and the username kept, but not the password. Usernames and passwords containing characters that are not allowed SHALL be rejected, never altered.

#### Scenario: Username is taken
- **WHEN** a visitor submits a username that already exists
- **THEN** the create-account page shows that it is taken, with the username still filled in

#### Scenario: Accented username
- **WHEN** a visitor submits the username "José"
- **THEN** no account is created and the page says accented letters are not allowed

### Requirement: Where account actions lead
Logging in or registering with a local return address SHALL lead there, including after a failed attempt; without one, both SHALL lead to `/apps`. Revoking connected-assistant access SHALL lead back to `/apps`. Logging out and deleting an account SHALL lead to `/`.

#### Scenario: Login without a return address
- **WHEN** a user logs in from `/account/login` with no return address
- **THEN** they land on `/apps`

#### Scenario: Registering with a return address
- **WHEN** a visitor sent to log in from a page that needs it creates an account instead
- **THEN** they land on that page

#### Scenario: Logout
- **WHEN** a logged-in user logs out
- **THEN** they land on `/` and the browser cache is cleared

### Requirement: Refused app access
A logged-in user opening, with a GET request, an app they are not allowed to use SHALL be sent to `/apps` with an error message. Other refused requests SHALL respond with 403.

#### Scenario: Non-admin opens an admin app
- **WHEN** a logged-in non-admin opens `/proxy/`
- **THEN** they are sent to `/apps` and shown the access-denied message
