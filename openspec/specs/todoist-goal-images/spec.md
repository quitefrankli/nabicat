# todoist-goal-images Specification

## Purpose

Lets users attach private images, such as screenshots, to their Todoist goals and progress entries, and view and remove them there.

## Requirements

### Requirement: Images can be attached to goals and progress entries
A user SHALL be able to attach images when creating or editing a goal, subgoal or progress entry. PNG, JPEG and WebP images SHALL be accepted. Attached images SHALL be stored only when the form is submitted.

#### Scenario: Progress with a screenshot
- **WHEN** a user adds progress with text and one attached image
- **THEN** the new entry shows the text with the image below it

#### Scenario: Image added to an existing goal
- **WHEN** a user edits a goal that has one image, attaches another and saves
- **THEN** the goal shows both images below its description, oldest first

#### Scenario: Form abandoned
- **WHEN** a user attaches an image and leaves without submitting
- **THEN** nothing is uploaded or stored

### Requirement: Images can be pasted or chosen
Every form that accepts images SHALL accept an image pasted into its text field, and SHALL offer a control that chooses image files from the device. Pasting content that includes text SHALL paste the text as usual and attach nothing.

#### Scenario: Paste a screenshot
- **WHEN** a user copies a screenshot and pastes it into the progress field
- **THEN** the image is attached to that form and the field's text is unchanged

#### Scenario: Paste text copied with a picture of itself
- **WHEN** the clipboard holds both text and an image, as when copying spreadsheet cells
- **THEN** the text is pasted and no image is attached

#### Scenario: Phone
- **WHEN** a user on a phone taps the image control
- **THEN** they can pick a photo from their device and it is attached

### Requirement: Attached images are previewed before submitting
A form SHALL show a preview of each attached image, with a control that removes it before submitting.

#### Scenario: Wrong image pasted
- **WHEN** a user pastes two images, removes the first preview and submits
- **THEN** only the second image is stored

### Requirement: Progress needs text or an image
A progress entry SHALL need text, at least one image, or both. An edit that would leave an entry with neither SHALL be rejected without changing it.

#### Scenario: Image only
- **WHEN** a user adds progress with an image and no text
- **THEN** the entry is saved and shows the image

#### Scenario: Entry emptied
- **WHEN** a user edits an image-only entry, removes its image and saves
- **THEN** the edit is rejected and the entry keeps its image

### Requirement: Images are shown as thumbnails that open full size
Images SHALL be shown as thumbnails below the text they belong to, on every page that shows that goal or entry's details. Activating a thumbnail by pointer, touch or keyboard SHALL open the image at a size that fits the screen, with a way to view it at its stored size.

#### Scenario: Open an image
- **WHEN** a user activates a thumbnail in a progress entry
- **THEN** the image opens over the page, and closing it returns them to the same place

#### Scenario: Completed goal
- **WHEN** a user expands a completed or failed goal that has images
- **THEN** its images are shown and can be opened

### Requirement: Uploaded images are normalised
Every image SHALL be re-encoded before it is stored, without embedded metadata, upright, and scaled down if a side exceeds a configured maximum that keeps the text in ordinary screenshots readable. The file's content, not its name or declared type, SHALL decide whether it is accepted.

#### Scenario: Photo with location data
- **WHEN** a user attaches a phone photo that contains GPS coordinates and an orientation flag
- **THEN** the stored image is upright and contains neither

#### Scenario: Disguised file
- **WHEN** a user submits an HTML file named `photo.png`
- **THEN** it is rejected and nothing is stored

### Requirement: Image uploads are limited
The server SHALL reject a submission that exceeds a configured request size, number of images or decoded image size, or that would take the user over a configured total for stored images. A rejected submission SHALL store nothing, SHALL explain why, and SHALL leave the user's text and attachments in the form.

#### Scenario: Images too large
- **WHEN** a user submits progress whose images exceed the request size limit
- **THEN** no entry is added, a message states the limit, and the text and previews remain

#### Scenario: One bad image among several
- **WHEN** a user submits two images and one cannot be decoded
- **THEN** neither is stored and no entry is added

### Requirement: Images are private to their owner
An image SHALL be served only to the logged-in user who attached it. Responses SHALL tell browsers and proxies not to store the image.

#### Scenario: Another user's image
- **WHEN** a logged-in user requests the address of another user's image
- **THEN** they receive 404

#### Scenario: Logged out
- **WHEN** a logged-out visitor requests an image's address
- **THEN** no image is served

### Requirement: Removed images are deleted
Removing an image, or deleting the entry, goal or account it belongs to, SHALL delete its stored file. Images on subgoals that are kept when their parent is deleted SHALL be kept. Existing backups are unaffected.

#### Scenario: Goal deleted with its subgoals
- **WHEN** a user deletes a goal together with its subgoals
- **THEN** the files of every image on those goals and their progress entries are deleted

#### Scenario: Subgoals kept
- **WHEN** a user deletes a goal but keeps its subgoals
- **THEN** only the deleted goal's images are deleted
