# Loft

Filesystem-backed publishing for gallery and raw HTML posts under `/loft`. Behaviour (visibility, ownership, quotas, uploads, landing page, viewer) is specified in `openspec/specs/loft-posts/spec.md`.

## Storage

Posts live at:

`~/.nabicat/data/loft/projects/<project>/<post>/`

Every post has an entry in the shared `loft/meta.json` with `type` (`gallery` or `raw`), `owner`, `visibility`, `title`, `date`, and for raw posts an optional `cover`.

- Raw posts: the uploaded `index.html` and assets in the post directory; the cover thumbnail is written to `thumbs/cover.<ext>.webp`.
- Gallery posts: description and ordered media `items` in the post's `template-data` entry; display-size WebP images and MP4 videos in the post directory; thumbnails at `thumbs/<filename>.webp`, recorded as the item's `thumb`.
- Quota and size limits are on `LoftConfig`.
- Metadata writes use `DataInterface.edit_meta`.

## UI

Loft uses a "scrapbook" look on top of the Honeydew tokens: dotted paper
background (`.loft-page`), a lined index-card sidebar, and polaroid cards and
gallery tiles with slight tilts and masking tape.

- The gallery viewer is in `loft.js`.
- Landing covers use the same lazy loader as gallery feeds: the container carries `data-gallery-loader` and the stagger/retry data attributes.
