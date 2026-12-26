# Proposal

## Why

Goals and progress entries are text only, so a screenshot that explains progress has to live somewhere else. Pasting one straight into a goal should be as quick as typing a note, and as private as the note itself.

## What Changes

- Attach images to a goal or to a progress entry, by pasting from the clipboard or choosing files.
- Show them as thumbnails below the text, each opening at full size. A progress entry can be images only.
- Remove images when editing, and delete their files with the image, entry or goal they belong to.
- Re-encode every image on upload, which strips embedded metadata such as location and rejects files that are not images.
- Encrypt images at rest like goal text, and keep them out of temporary files while they are uploaded or served. The same protection for request and response bodies then covers goal text.

Out of scope:

- Images inside the description or entry text, drag-and-drop upload, and annotation.
- The ChatGPT action and its API, which stay unchanged and do not mention images.
- File Store, whose uploads and downloads appear to have the same temporary-file gap. That needs its own change.

## Capabilities

### New Capabilities

- `todoist-goal-images`: attaching, viewing and removing images on goals and progress entries, with their limits and access rules.

### Modified Capabilities

- `data-encryption`: goal images join the encrypted stores, and Todoist request and response bodies are never written to temporary files in plaintext.

## Impact

- **Todoist:** data model, goal routes, a new image route, templates, JS and CSS.
- **Shared code:** Loft's image normaliser moves to a shared module; request parsing in `web_app/app.py` keeps ordinary request bodies in memory.
- **Deployment:** new Todoist locations in `nabicat.conf`, installed by the normal deploy.
- **Data:** a new `images/` folder per user in the Todoist store, included in backups. No migration.
- **Dependencies:** none added.
