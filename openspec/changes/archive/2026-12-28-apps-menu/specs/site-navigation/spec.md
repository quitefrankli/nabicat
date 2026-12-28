# Spec Delta

## REMOVED Requirements

### Requirement: Account controls in the Loft navbar
**Reason**: Every page now has the same controls, for admins and other users alike.
**Migration**: See "Navbar on every page".

## ADDED Requirements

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

## MODIFIED Requirements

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
