# Loft

Filesystem-backed publishing for gallery and raw HTML posts under `/loft`, plus the site's front page at `/`. Behaviour (visibility, ownership, quotas, uploads, front page, contents card, topic pages, viewer) is specified in `openspec/specs/loft-posts/spec.md`.

## Storage

Posts live at:

`~/.nabicat/data/loft/projects/<project>/<post>/`

Every post has an entry in the shared `loft/meta.json` with `type` (`gallery` or `raw`), `owner`, `visibility`, `title`, `date`, and for raw posts an optional `cover`.

- Raw posts: the uploaded `index.html` and assets in the post directory, unpacked in `loft/.raw-post-staging/` and moved into place as a whole; the cover thumbnail is written to `thumbs/cover.<ext>.webp`.
- Gallery posts: description and ordered media `items` in the post's `template-data` entry; display-size WebP images and MP4 videos in the post directory; thumbnails at `thumbs/<filename>.webp`, recorded as the item's `thumb`.
- Quota and size limits are on `LoftConfig`.
- Metadata writes use `DataInterface.edit_meta`.

## UI

Loft uses a "scrapbook" look on top of the Honeydew tokens: every page sits on
a kraft board with a garland of cutouts and a handwritten contents card, with
polaroids and paper sheets held on by masking tape. Handwritten text uses
Caveat (see `UIUX.md`).

- The gallery viewer is in `loft.js`.
- Thumbnails on scrapbook pages and in gallery feeds use the same lazy loader: the container carries `data-gallery-loader` and the concurrency/stagger/retry data attributes. Only one loader container per page is used, so post pages leave it off the board and the gallery article carries it.

### The board (every Loft page)

- `loft_shell.html` is the layout: cutouts, contents card and a `board` block. Every Loft page extends it, directly or through `loft_scrapbook.html`. Raw posts and forms go on a `.loft-sheet`; gallery polaroids sit straight on the kraft.
- `loft_contents.html` marks the current entry from `topic` (topic pages), `project_name` (post and edit pages) or the endpoint (front page, new post), and counts "everything" itself, so views pass only `posts_by_project`.
- The contents card is sticky on wide screens, which is why the board uses `overflow: clip` rather than `hidden`.

### Scrapbook pages (front page and topic pages)

- `render_scrapbook(topic=None)` in `__init__.py` renders both: the app-level `home` view calls it without a topic, `view_project` with one. Pieces are `ScrapbookPiece`s, from `DataInterface.get_home_collage` on the front page and from the topic's `PostSummary` covers on topic pages; a piece without an image renders as a note card.
- `loft_scrapbook.html` includes `loft_pieces.html`. It and the shell's partials also render from the app-level `/` route, so they must use absolute endpoints (`loft.view_post`, not `.view_post`) and get `loft_config` passed in rather than from the blueprint context processor.
- Front-page slots are `nth-child` rules in `loft.css` (percentages of a fixed-aspect board), one set for desktop and one under the `768px` breakpoint. `LoftConfig.home_collage_count` must match the number of desktop slots; pieces past `home_collage_phone_count` carry `.loft-piece-wide-only` and are hidden on phones. Topic pages lay pieces out in wrapping rows instead.
- `loft.js` adds random tilt and offset to each piece through `--jitter-*` custom properties, within the `LoftConfig.scrapbook_max_*` limits passed as data attributes, and opens the contents card (`<details>`) on wide screens.
- Cutout shapes are SVG `<symbol>`s placed with `<use>`; their colours are presentation attributes because page CSS does not reliably reach into `<use>` instances. Position, string length, size and swing timing are per-shape custom properties in `loft.css`; the existing reduced-motion rule for `.loft-page` stops the swing.
