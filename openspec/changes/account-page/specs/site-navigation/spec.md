# Spec Delta

## ADDED Requirements

### Requirement: Account controls in the Loft navbar
The navbar of the front page and every other Loft page SHALL offer login to logged-out viewers, and SHALL show logged-in viewers an account icon and their username, linking to `/accounts`. For admins only, it SHALL also link to `/apps`.

#### Scenario: Visitor sees the navbar
- **WHEN** an anonymous visitor opens `/`
- **THEN** the navbar shows a login link, and no username or link to `/apps`

#### Scenario: Regular user sees the navbar
- **WHEN** a logged-in non-admin opens `/`
- **THEN** the navbar shows their username linking to `/accounts`, and no link to `/apps`

#### Scenario: Admin sees the navbar
- **WHEN** a logged-in admin opens `/`
- **THEN** the navbar shows their username linking to `/accounts`, and a link to `/apps`

### Requirement: Account page
`/accounts` SHALL show logged-in viewers their username and whether they are an admin, and SHALL offer logout, changing the password, revoking connected-assistant access and account deletion. Logged-out viewers SHALL be sent to log in, and then back to `/accounts`.

#### Scenario: User manages their account
- **WHEN** a logged-in user follows their username in the navbar
- **THEN** they see the account page with logout, changing the password, revoking assistant access and account deletion

#### Scenario: Logged-out visitor
- **WHEN** a logged-out visitor opens `/accounts` and logs in
- **THEN** they land on `/accounts`

### Requirement: Changing the password
Changing a password SHALL require the current password and SHALL apply the same character rule as creating an account. It SHALL end every other browser session of that user, keep the current one, and lead back to `/accounts`. A rejected change SHALL leave the password and all sessions unchanged. Connected assistants SHALL stay connected until revoked.

#### Scenario: Password changed
- **WHEN** a user signed in on two browsers changes their password in one of them
- **THEN** that browser stays signed in, the other is signed out, and only the new password logs in

#### Scenario: Wrong current password
- **WHEN** a user submits a wrong current password
- **THEN** the page says so, and the old password still works on every browser

## MODIFIED Requirements

### Requirement: Public front page
The site root SHALL show Loft's front page: the home collage with its contents card. It SHALL contain no links to individual apps, for every viewer; its content links only to Loft posts and topics, and to creating a post, which takes anonymous visitors through creating an account or signing in first.

#### Scenario: Visitor opens the site
- **WHEN** an anonymous visitor opens `/`
- **THEN** they see the home collage and contents card, and the page links to no app

#### Scenario: Logged-in admin opens the site
- **WHEN** a logged-in admin opens `/`
- **THEN** the page still links to no individual app

### Requirement: App launcher
`/apps` SHALL list the apps the viewer can use, grouped as public, private and, for admins only, admin apps. It SHALL show the build version and the browser cache controls. Logged-out viewers SHALL be offered login; logged-in viewers SHALL be offered a link to `/accounts`.

#### Scenario: Anonymous viewer opens the launcher
- **WHEN** an anonymous viewer opens `/apps`
- **THEN** the public and private apps are listed, admin apps are not, and a login link is shown

#### Scenario: Admin opens the launcher
- **WHEN** a logged-in admin opens `/apps`
- **THEN** the admin apps are listed too, with a link to their account page

### Requirement: Where account actions lead
Logging in or registering with a local return address SHALL lead there, including after a failed attempt; without one, both SHALL lead to `/apps`. Revoking connected-assistant access SHALL lead back to `/accounts`. Logging out and deleting an account SHALL lead to `/`.

#### Scenario: Login without a return address
- **WHEN** a user logs in from `/account/login` with no return address
- **THEN** they land on `/apps`

#### Scenario: Registering with a return address
- **WHEN** a visitor sent to log in from a page that needs it creates an account instead
- **THEN** they land on that page

#### Scenario: Logout
- **WHEN** a logged-in user logs out
- **THEN** they land on `/` and the browser cache is cleared
