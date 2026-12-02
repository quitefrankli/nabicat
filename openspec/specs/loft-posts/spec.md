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

### Requirement: Landing page
The Loft landing page SHALL list every post visible to the viewer, newest first, as cards showing title, type, cover image and item count. A post's cover SHALL be its raw-post cover, otherwise its first item thumbnail, otherwise its first image.

#### Scenario: Newest first
- **WHEN** the landing page lists two visible posts with different dates
- **THEN** the more recent post appears first

### Requirement: Gallery viewer
Gallery media SHALL open in a full-screen viewer with previous and next controls, arrow-key and swipe navigation, and a position counter. Escape and the browser back button SHALL close the viewer.

#### Scenario: Back button closes the viewer
- **WHEN** the viewer is open and the user presses the browser back button
- **THEN** the viewer closes and the gallery page remains
