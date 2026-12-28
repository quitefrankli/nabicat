# site-navigation Specification

## Purpose

Defines NabiCat's entry points: the public front page visitors land on, the app launcher, and where account actions and refused access lead, so every app stays reachable and shareable.

## Requirements

### Requirement: Public front page
The site root SHALL show Loft's front page: the home collage with its contents card. Outside the navbar it SHALL contain no links to apps, for every viewer; its content links only to Loft posts and topics, and to creating a post, which takes anonymous visitors through creating an account or signing in first.

#### Scenario: Visitor opens the site
- **WHEN** an anonymous visitor opens `/`
- **THEN** they see the home collage and contents card, and the page links to no app

#### Scenario: Logged-in admin opens the site
- **WHEN** a logged-in admin opens `/`
- **THEN** only the navbar's menu links to apps

### Requirement: App launcher
`/apps` SHALL list the apps the viewer can use, grouped as public, private and, for admins only, admin apps. It SHALL show the build version and the browser cache controls.

#### Scenario: Anonymous viewer opens the launcher
- **WHEN** an anonymous viewer opens `/apps`
- **THEN** the public and private apps are listed and admin apps are not

#### Scenario: Admin opens the launcher
- **WHEN** a logged-in admin opens `/apps`
- **THEN** the admin apps are listed too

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

### Requirement: Refused app access
A logged-in user opening, with a GET request, an app they are not allowed to use SHALL be sent to `/apps` with an error message. Other refused requests SHALL respond with 403.

#### Scenario: Non-admin opens an admin app
- **WHEN** a logged-in non-admin opens `/proxy/`
- **THEN** they are sent to `/apps` and shown the access-denied message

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

### Requirement: Navbar on every page
The navbar of every page SHALL show logged-out viewers an account icon leading to the login page, which also offers creating an account; both SHALL return to the page being viewed. It SHALL show them no link to `/apps` or menu of apps. It SHALL show logged-in viewers a link to `/accounts` with an account icon, and their username where there is room, and a menu of the apps they can use that ends with a link to `/apps`.

#### Scenario: Visitor sees the navbar
- **WHEN** an anonymous visitor opens `/`
- **THEN** the navbar shows an account icon leading to the login page, and no apps menu

#### Scenario: Reader creates an account
- **WHEN** a visitor reading a Loft post follows the account icon and creates an account
- **THEN** they land back on that post

#### Scenario: User switches apps
- **WHEN** a logged-in user opens the apps menu in Metrics and picks Todoist
- **THEN** Todoist opens

#### Scenario: Admin apps in the menu
- **WHEN** a logged-in user opens the apps menu
- **THEN** it lists admin apps only if they are an admin

### Requirement: Launcher kept out of search engines' sitemap
The sitemap SHALL NOT list `/apps`.

#### Scenario: Sitemap requested
- **WHEN** a search engine fetches `/sitemap.xml`
- **THEN** it lists the front page and public Loft posts, but not `/apps`
