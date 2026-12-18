# Spec Delta

## Purpose

Defines NabiCat's entry points: the public front page visitors land on, the app launcher, and where account actions and refused access lead, so every app stays reachable and shareable.

## ADDED Requirements

### Requirement: Public front page
The site root SHALL show Loft's front page: the home collage with its contents card. It SHALL contain no links to apps and no login link, for every viewer; its only links lead to Loft posts and topics, and to creating a post for logged-in users.

#### Scenario: Visitor opens the site
- **WHEN** an anonymous visitor opens `/`
- **THEN** they see the home collage and contents card, and the page links to no app and offers no login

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

### Requirement: Where account actions lead
Logging in with a local return address SHALL lead there; logging in without one, and registering, SHALL lead to `/apps`. Revoking connected-assistant access SHALL lead back to `/apps`. Logging out and deleting an account SHALL lead to `/`.

#### Scenario: Login without a return address
- **WHEN** a user logs in from `/account/login` with no return address
- **THEN** they land on `/apps`

#### Scenario: Logout
- **WHEN** a logged-in user logs out
- **THEN** they land on `/` and the browser cache is cleared

### Requirement: Refused app access
A logged-in user opening, with a GET request, an app they are not allowed to use SHALL be sent to `/apps` with an error message. Other refused requests SHALL respond with 403.

#### Scenario: Non-admin opens an admin app
- **WHEN** a logged-in non-admin opens `/proxy/`
- **THEN** they are sent to `/apps` and shown the access-denied message
