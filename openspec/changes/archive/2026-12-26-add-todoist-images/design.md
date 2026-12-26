# Design

## Context

See proposal.md for motivation and the specs for required behaviour. What shapes the approach:

- `goals.json` is one sealed file per user, loaded and rewritten whole on every edit, so image bytes cannot go in it.
- `encryption_client.encrypt` binds each sealed file to its path (`store_label`), and that path includes the user's folder.
- All Todoist forms submit through `data-async-mutation`: `FormData(form)` is posted, then the page content is swapped.
- Todoist routes already fall under the default 10 MiB request cap (`request_max_bytes`; nginx allows 11 MiB).
- Two layers write large bodies to temporary files in plaintext. Werkzeug spools multipart files over 500 KB. nginx, at its default buffer sizes, spools request bodies over about 16 KB, and responses that a client reads slowly.

## Goals / Non-Goals

**Goals:**
- Reuse the existing encryption, image normalisation and form submission paths.
- No separate upload step, so there are no half-attached images to track.

**Non-Goals:**
- A generic attachment system shared between subapps.

## Decisions

### Store references in the goal, bytes in one sealed file per image
`Goal` and `GoalLog` each gain `images: list[str]`, oldest first, holding random UUIDs. The bytes live at `todoist/<user folder>/images/<id>.webp`, sealed with the file's `store_label`. Backup, account deletion and tamper detection then work through existing code.

*Alternatives:* base64 in `goals.json` makes every edit rewrite every image. Reusing File Store would show screenshots among the user's files, let them be deleted from there, and use up its quota.

### Upload with the form
Images are sent as `images` parts of the existing create, edit, log and log-edit posts. The browser keeps chosen files in the form's own `<input type="file" multiple>` by assigning `input.files` from a `DataTransfer`, so `FormData(form)` needs no changes. Edit forms send `remove_images` for each stored image the user removes.

*Alternative:* uploading on paste shows progress sooner, but needs draft records and clean-up of abandoned ones.

### Normalise and write first, then commit
A route decodes and re-encodes all images, checks the limits, writes the sealed files, and only then opens `edit_goals`. This keeps slow work outside the lock. If the edit fails or is rejected, the route deletes the files it just wrote.

### Delete files by comparing references
Todoist's `edit_goals` wrapper collects the image IDs referenced before and after the block. Once the save succeeds it deletes the files that are no longer referenced. Every present and future delete path is covered, including the API's, without each remembering to do so. A failed file deletion is logged and does not fail the request.

### Share Loft's normaliser
`normalize_image_to_webp` and its error type move from `web_app/loft/image_processing.py` to `web_app/image_processing.py`. The function takes a path or a binary stream, with the pixel limit and allowed formats as parameters, and Loft passes its current values. Todoist decodes from memory and never writes a source file.

Todoist stores a single WebP with a longest side of 2560 px at quality 90, and CSS scales it for thumbnails. A separate thumbnail file would double the sealed files and deletions to save little on images of a few hundred KB.

### Limits in `TodoistConfig`
| Limit | Value |
|---|---|
| Images per submission | 10 |
| Longest stored side | 2560 px |
| Decoded pixels per image | 50 million |
| Stored images per user | 200 MiB |

The request size stays at the shared `request_max_bytes`. The page receives the limits as data attributes, so the browser can refuse early with the same numbers. The per-user total is the size of the user's `images/` folder. Two simultaneous uploads could slightly exceed it, which is acceptable.

### Serve through one route
`GET /todoist/images/<id>.webp` accepts only UUIDs and reads from the current user's folder, so another user's ID is simply not found. It sends `private, no-store`; `nosniff` is already set site-wide. A locked server gives 503 through the existing handler.

### Keep bodies in memory
- **Flask:** `NabicatRequest._get_file_stream` returns an `EncryptedSpool` for every upload: small files stay in memory, and larger ones spill to a temp file encrypted with a random key held only in memory.
- **nginx:** a location for `/todoist/` pages and posts, and one for `/todoist/images/`. Both set `proxy_max_temp_file_size 0`. The first also sets `client_body_buffer_size` equal to `client_max_body_size`, and the second uses the `assets` rate-limit zone. `/todoist/static/` keeps its current handling.

*Alternative:* `proxy_request_buffering off` also avoids the file, but lets a slow upload occupy a server thread throughout. File Store's uploads use it, as they are too large to buffer.

### Report rejections without losing the form
An image rejection returns 4xx with a JSON message. The current submit handler swaps the page only on success, so the text and previews survive. `refreshPageContent` gains the ability to surface a JSON error message in place of its generic one. A body over the request cap is refused in the browser first; if it still reaches the server, the 413 shows the limit.

### Interface
- One Jinja macro renders the image field (button, hidden input, preview strip) and another renders stored thumbnails, used by both goals and entries.
- `paste` is handled by one delegated listener, so it survives page swaps. It takes images only if the clipboard has no `text/plain`.
- The progress field's `required` is dropped while an image is attached.
- Stored thumbnails follow the lazy-loading rule in `UIUX.md`, and load only when their goal is expanded.
- One shared Bootstrap modal is the viewer. It fits the image to the screen and links to the stored size.

### Logging
The existing goal and log events gain `images_added` and `images_removed` counts. New events cover rejected uploads (with a reason code) and failed file deletions. No file names or image contents are logged.

## Risks / Trade-offs

- [A crash between writing a file and saving the goal leaves an unreferenced sealed file] → It is encrypted and readable only by its owner. Extending `remove-orphans` to per-user stores is left until this proves to matter.
- [`no-store` means images are fetched again after a page swap] → Only images in expanded goals load, and each is small. This is the cost of not leaving them in the browser's disk cache.
- [With response temp files off, a slow client holds a server thread for longer] → Todoist, Metrics and API responses are small. A slow File Store download can hold one of the 32 threads throughout, but only for signed-in users.
- [In-memory upload buffers in nginx, up to 11 MiB per request] → The buffer is sized to the request, and the existing rate limit applies.
- [Operating-system swap can still hold plaintext memory] → Already true of all decrypted data; unchanged here.
- [The ChatGPT action shows an image-only entry with empty text] → Accepted, as the action is expected to be retired.

## Migration Plan

1. Deploy normally. New fields default to empty, so existing files load unchanged, and the deploy script installs and tests the nginx configuration.
2. Rollback: the old version ignores `images` and drops the references on the next edit of that user's goals. The image files stay on disk. To recover the references, restore a backup.
