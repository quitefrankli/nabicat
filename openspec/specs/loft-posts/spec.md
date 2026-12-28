# loft-posts Specification

## Purpose
Loft publishes gallery posts and uploaded raw HTML posts, grouped by topic, with per-post visibility, owner-based editing and per-user storage quotas.

## Requirements

### Requirement: Post visibility
Every post SHALL have a visibility of public, unlisted or restricted; posts without one are public. Public posts SHALL be listed and viewable by everyone. Unlisted posts SHALL be viewable by anyone with the link but listed only for admins. Restricted posts SHALL be listed and viewable only by admins and elevated users; to everyone else a restricted post and its assets SHALL respond as not found.

#### Scenario: Anonymous visitor opens an unlisted post
- **WHEN** an anonymous visitor opens an unlisted post's link
- **THEN** the post is shown, but it does not appear in the visitor's listings

#### Scenario: Regular user requests a restricted post asset
- **WHEN** a non-elevated user requests a restricted post or any of its files
- **THEN** the response is 404

### Requirement: Editing and deleting posts
Only the post's owner or an admin SHALL edit, add media to, remove media from, or delete a post. Posts without an owner SHALL be editable only by admins. Rejected attempts SHALL respond with 403.

#### Scenario: Owner edits their post
- **WHEN** the owner of a post edits it
- **THEN** the change is saved

#### Scenario: Other user tries to delete a post
- **WHEN** a logged-in user who is neither the owner nor an admin tries to delete a post
- **THEN** the request is rejected with 403

#### Scenario: Legacy post without an owner
- **WHEN** a non-admin user tries to edit a post that has no owner
- **THEN** the request is rejected with 403

### Requirement: Creating gallery posts
Logged-in users SHALL be able to create gallery posts with a topic, a title, an optional description and optional images and videos. Topic and title SHALL be required. Creating a post together with media SHALL be atomic: if the media cannot be stored, the post SHALL NOT be created.

#### Scenario: Missing title
- **WHEN** a user submits a new gallery post without a title
- **THEN** the post is not created and the user is told the title is required

#### Scenario: Media upload fails during creation
- **WHEN** the media submitted with a new post cannot be stored
- **THEN** no post is created and the error is reported

### Requirement: Gallery media processing
Gallery images SHALL be stored as display-size WebP and videos as MP4, each with a small preview thumbnail. Landing covers, gallery tiles and edit tiles SHALL use the thumbnail and the full-screen viewer SHALL use the full file. Items that have no thumbnail SHALL fall back to the full file. Gallery posts SHALL be rendered from the current templates on every view, so renderer and style changes apply to existing posts without resaving them.

#### Scenario: Item uploaded before thumbnails existed
- **WHEN** a gallery item has no thumbnail
- **THEN** its tile shows the full media file

### Requirement: Storage quotas
Gallery media and thumbnails SHALL count towards the storage quota of the post's owner, regardless of who uploads them. Admins and elevated users SHALL have the larger configured quota, other users the smaller one. An upload that would exceed the owner's quota SHALL be rejected without storing any of its files.

#### Scenario: Upload over quota
- **WHEN** a non-admin user's upload would take their Loft storage above their quota
- **THEN** the upload is rejected with a quota error and nothing from it is stored

#### Scenario: Admin adds media to another user's post
- **WHEN** an admin adds media to a post owned by another user
- **THEN** the media counts towards the post owner's quota

### Requirement: Raw post upload
Admins SHALL be able to publish raw HTML posts through the API by uploading a zip containing `index.html` and its assets, with a title, an optional visibility and an optional date. Archives with paths escaping the post directory and unknown visibilities SHALL be rejected. An optional `cover.webp`, `.png`, `.jpg` or `.jpeg` at the archive root SHALL be thumbnailed and used as the post's landing cover; an undecodable cover SHALL reject the upload.

#### Scenario: Archive with path traversal
- **WHEN** an uploaded archive contains a member path outside the post directory
- **THEN** the upload is rejected with 400

#### Scenario: Undecodable cover
- **WHEN** an uploaded archive's cover image cannot be decoded
- **THEN** the upload is rejected with 400

### Requirement: Gallery viewer
Gallery media SHALL open in a full-screen viewer with previous and next controls, arrow-key and swipe navigation, and a position counter. Escape and the browser back button SHALL close the viewer.

#### Scenario: Back button closes the viewer
- **WHEN** the viewer is open and the user presses the browser back button
- **THEN** the viewer closes and the gallery page remains

### Requirement: Loft front page
Loft's front page SHALL be served at `/` as the home collage with a contents card. `/loft` SHALL redirect to `/`. Posts SHALL be reached through the collage, the contents card and topic pages.

#### Scenario: Old landing address
- **WHEN** a viewer opens `/loft`
- **THEN** they are redirected to `/`

### Requirement: Contents card
Every Loft page (the front page, topic pages, post pages and the new-post and edit pages) SHALL show a contents card listing each topic that has at least one post listed for the viewer, ordered by the date of its most recent such post, newest first, with the number of such posts. The page being shown SHALL be marked; on a post or edit page, the post's topic SHALL be marked. Except on the front page, the card's heading SHALL lead to `/`.

#### Scenario: Topic with only restricted posts
- **WHEN** an anonymous visitor opens `/` and a topic holds only restricted posts
- **THEN** that topic is not listed on the contents card

#### Scenario: Counts follow visibility
- **WHEN** a topic has two public posts and one unlisted post
- **THEN** the contents card shows 2 to a regular user and 3 to an admin

#### Scenario: Post page marks its topic
- **WHEN** a visitor opens a post in topic `cats`
- **THEN** the contents card is shown with `cats` marked

#### Scenario: Newest topic first
- **WHEN** a post is added to a topic that was last on the contents card
- **THEN** that topic is listed first

#### Scenario: Hidden post does not move its topic
- **WHEN** the most recent post of a topic is restricted
- **THEN** visitors see the topic placed by its most recent public post

#### Scenario: Back to the front page
- **WHEN** a visitor on a topic or post page follows the contents card's heading
- **THEN** the front page opens

### Requirement: Posting from the contents card
The contents card SHALL offer creating a post. Logged-in users SHALL go straight to the new-post page; anonymous visitors SHALL be led to the create-account page first, from where they can also sign in.

#### Scenario: New post entry
- **WHEN** a logged-in user opens `/`
- **THEN** the contents card links to the new-post page

#### Scenario: Visitor wants to post
- **WHEN** an anonymous visitor follows the contents card's invitation to post and creates an account
- **THEN** they land on the new-post page

### Requirement: Topic pages
`/loft/<topic>/` SHALL show, in the same scrapbook style, every post of that topic listed for the viewer, newest first, one piece per post captioned with its title. A piece SHALL show the post's cover: its raw-post cover, otherwise its first item thumbnail, otherwise its first image. A post without any of these SHALL appear as a note card with its title. A topic with exactly one post listed for the viewer SHALL redirect to that post. A topic with no post listed for the viewer SHALL respond as not found.

#### Scenario: Newest first
- **WHEN** a topic page shows two posts with different dates
- **THEN** the more recent post appears first

#### Scenario: Raw post without a cover
- **WHEN** a topic of several posts holds a raw post with no cover
- **THEN** it appears as a note card with its title

#### Scenario: Restricted topic for a visitor
- **WHEN** an anonymous visitor opens the page of a topic that holds only restricted posts
- **THEN** the response is 404

#### Scenario: Single post
- **WHEN** a visitor opens a topic that has one public post and one restricted post
- **THEN** they are taken to the public post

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
- **THEN** the front page shows the contents card and a note that there are no pictures yet

### Requirement: Opening a post from the scrapbook
Activating a collage picture or a topic-page piece, by click, tap or keyboard, SHALL open the post it belongs to.

#### Scenario: Tap a collage picture
- **WHEN** a visitor taps a picture in the collage
- **THEN** the post that picture belongs to opens

### Requirement: Scrapbook on phones
At narrow viewport widths the front page and topic pages SHALL use a layout made for phones. The collage SHALL show no more than the configured phone picture count, and the contents card SHALL stay folded until opened, naming the topic shown or marked, if any. Nothing SHALL make the page scroll sideways.

#### Scenario: Phone-width viewport
- **WHEN** `/` is shown at 375px wide
- **THEN** the collage shows at most the phone picture count, the contents card is folded, and the page does not scroll sideways

### Requirement: Collage motion
The scrapbook's hanging decorations SHALL sway gently and react when touched or hovered. When the viewer's system asks for reduced motion, they SHALL stay still. Motion SHALL never be needed to open a post or choose a topic.

#### Scenario: Reduced motion
- **WHEN** a viewer with reduced motion enabled opens `/`
- **THEN** the hanging decorations do not move

### Requirement: Replacing a raw post
Uploading a raw post that already exists SHALL replace all of its files. The post SHALL keep its current visibility unless the upload gives one. A rejected upload SHALL leave the existing post unchanged.

#### Scenario: New version of a restricted post
- **WHEN** an admin uploads a new version of a restricted post without giving a visibility
- **THEN** the post stays restricted and only the new version's files remain

#### Scenario: Rejected new version
- **WHEN** an uploaded new version of a post is rejected
- **THEN** the existing post is still shown as before
