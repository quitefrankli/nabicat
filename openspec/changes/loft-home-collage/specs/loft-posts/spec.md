# Spec Delta

## REMOVED Requirements

### Requirement: Landing page
**Reason**: The list of every post as cards is replaced by the home collage at `/` and by topic pages, reached through the contents card.
**Migration**: `/loft` redirects to `/`. Each topic's posts, newest first, are at `/loft/<topic>/`. Post addresses are unchanged.

## ADDED Requirements

### Requirement: Loft front page
Loft's front page SHALL be served at `/` as the home collage with a contents card. `/loft` SHALL redirect to `/`. Posts SHALL be reached through the collage, the contents card and topic pages.

#### Scenario: Old landing address
- **WHEN** a viewer opens `/loft`
- **THEN** they are redirected to `/`

### Requirement: Contents card
Every Loft page (the front page, topic pages, post pages and the new-post and edit pages) SHALL show a contents card listing "everything", which leads to `/`, and each topic that has at least one post listed for the viewer, alphabetically, with the number of such posts. The page being shown SHALL be marked; on a post or edit page, the post's topic SHALL be marked.

#### Scenario: Topic with only restricted posts
- **WHEN** an anonymous visitor opens `/` and a topic holds only restricted posts
- **THEN** that topic is not listed on the contents card

#### Scenario: Counts follow visibility
- **WHEN** a topic has two public posts and one unlisted post
- **THEN** the contents card shows 2 to a regular user and 3 to an admin

#### Scenario: Post page marks its topic
- **WHEN** a visitor opens a post in topic `cats`
- **THEN** the contents card is shown with `cats` marked

### Requirement: Posting from the contents card
The contents card SHALL offer creating a post. Logged-in users SHALL go straight to the new-post page; anonymous visitors SHALL be led to the create-account page first, from where they can also sign in.

#### Scenario: New post entry
- **WHEN** a logged-in user opens `/`
- **THEN** the contents card links to the new-post page

#### Scenario: Visitor wants to post
- **WHEN** an anonymous visitor follows the contents card's invitation to post and creates an account
- **THEN** they land on the new-post page

### Requirement: Topic pages
`/loft/<topic>/` SHALL show, in the same scrapbook style, every post of that topic listed for the viewer, newest first, one piece per post captioned with its title. A piece SHALL show the post's cover: its raw-post cover, otherwise its first item thumbnail, otherwise its first image. A post without any of these SHALL appear as a note card with its title. A topic with no post listed for the viewer SHALL respond as not found.

#### Scenario: Newest first
- **WHEN** a topic page shows two posts with different dates
- **THEN** the more recent post appears first

#### Scenario: Raw post without a cover
- **WHEN** a topic holds a raw post with no cover
- **THEN** it appears as a note card with its title

#### Scenario: Restricted topic for a visitor
- **WHEN** an anonymous visitor opens the page of a topic that holds only restricted posts
- **THEN** the response is 404

### Requirement: Home collage pictures
The home collage SHALL show images picked at random on each page load from public gallery posts, using their thumbnails. It SHALL NOT show videos, raw-post covers, or anything from unlisted or restricted posts, whoever is viewing. Pictures SHALL come from different posts while enough posts have images. It SHALL show at most the configured number of pictures, and none when no public gallery post has an image.

#### Scenario: Admin views the collage
- **WHEN** an admin opens `/` and a restricted gallery post has images
- **THEN** none of that post's images appear in the collage

#### Scenario: Video items are skipped
- **WHEN** a public gallery post holds only videos
- **THEN** none of its items appear in the collage

#### Scenario: Pictures from different posts
- **WHEN** there are at least as many public gallery posts with images as collage slots
- **THEN** no two collage pictures come from the same post

#### Scenario: No public images
- **WHEN** no public gallery post has an image
- **THEN** the front page shows the contents card and a note that nothing has been pinned yet

### Requirement: Opening a post from the scrapbook
Activating a collage picture or a topic-page piece, by click, tap or keyboard, SHALL open the post it belongs to.

#### Scenario: Tap a collage picture
- **WHEN** a visitor taps a picture in the collage
- **THEN** the post that picture belongs to opens

### Requirement: Scrapbook on phones
At narrow viewport widths the front page and topic pages SHALL use a layout made for phones. The collage SHALL show no more than the configured phone picture count, and the contents card SHALL stay folded, naming the page shown, until opened. Nothing SHALL make the page scroll sideways.

#### Scenario: Phone-width viewport
- **WHEN** `/` is shown at 375px wide
- **THEN** the collage shows at most the phone picture count, the contents card is folded, and the page does not scroll sideways

### Requirement: Collage motion
The scrapbook's hanging decorations SHALL sway gently and react when touched or hovered. When the viewer's system asks for reduced motion, they SHALL stay still. Motion SHALL never be needed to open a post or choose a topic.

#### Scenario: Reduced motion
- **WHEN** a viewer with reduced motion enabled opens `/`
- **THEN** the hanging decorations do not move
