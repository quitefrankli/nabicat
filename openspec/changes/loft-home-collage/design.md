# Design

## Context

- `/` is the app-level `home` endpoint (`web_routes.py`), rendering `home.html`: the launcher, build version, cache controls and account links. `url_for('home')` is used by login, logout, revoke and delete in `account_api.py`, by `redirect_with_access_denied` via `ConfigManager.access_denied_redirect_endpoint`, and by `error.html` and `encryption_locked.html`.
- Loft is mounted at `/loft`. `loft.index` renders `loft_index.html`, a sidebar plus a card list. `loft.view_project` (`/loft/<project>/`) redirects to the topic's first post, or to `loft.index?open=<project>`. Loft templates use blueprint-relative endpoints (`url_for('.view_post')`), and `loft_config` reaches templates through a blueprint-only context processor. Both only work inside the `loft` blueprint.
- `get_posts_by_project(user)` already applies listing visibility and returns `PostSummary` objects with title, date, type and cover (raw cover, else first item thumbnail, else first image). Gallery items carry `type` (`image`/`video`) and `thumb`. Loft metadata is unencrypted.
- Flash messages and `?clear_cache=1` handling (`cache-manager.js`) are loaded by `root_base.html`, so they work on any page.
- Project rules keep CSS and JS in static files. No template uses inline `style` attributes.

## Goals / Non-Goals

**Goals:**
- One scrapbook page renderer serving both the front page and topic pages.
- A collage that looks hand-arranged on every load without ever breaking its layout, for any number of posts.
- Keep existing `url_for('home')` callers correct with the fewest edits.

**Non-Goals:**
- Curating or pinning collage pictures. The choice is random for now.
- Changing post URLs, or the layout inside raw posts.
- Paginating topic pages. Topics are small. Revisit if one grows past a few dozen posts.
- A JavaScript-free hanging animation. Without JavaScript the scrapbook still renders and works, just without random jitter.

## Decisions

### Routing
- `home` stays the endpoint for `/` and renders the scrapbook in front-page mode. Logout, account deletion and the error and locked pages keep pointing at `home`, which now means the public front page.
- A new app-level `apps` endpoint at `/apps` renders today's launcher (`home.html` renamed `apps.html`). Login without `next`, revoke, and `access_denied_redirect_endpoint` switch to `apps`.
- `loft.index` returns a permanent redirect to `home`. `legacy_loft_redirect` points `/hammock` straight at `home` and `/hammock/<path>` at `/loft/<path>`, as before.
- `loft.view_project` renders the scrapbook in topic mode. The existing fallback that redirects `/loft/<x>/` to a same-named post is kept for old links. Otherwise a topic with no listed posts aborts with 404.

*Alternative:* serve topics at `/?topic=<name>`. Rejected: `/loft/<topic>/` already exists, sits beside its posts and reads naturally.

### One scrapbook renderer in the Loft package
`web_app/loft` exposes `render_scrapbook(*, topic: str | None)`, called by `home` and `loft.view_project`. It builds the contents-card entries from `get_posts_by_project(current_user)`, the pieces, and `loft_config`, and renders `loft_scrapbook.html`. That template extends `loft_base.html` and includes the `loft_contents.html`, `loft_pieces.html` and `loft_cutouts.html` partials. Every Loft template these use builds URLs from absolute endpoints (`loft.view_post`, `loft.post_asset`, `loft.new_post`, `loft.view_project`), so it renders outside the blueprint. `loft_index.html` is deleted. The navbar brand shows the site name on these pages.

*Alternative:* register the Loft blueprint a second time at `/`. Rejected: it would duplicate every Loft route under the root.

### Front-page pictures: `DataInterface.get_home_collage(count)`
The method reads metadata once. It keeps gallery posts whose visibility is public, ignoring the viewer, and only items with `type == "image"`. It shuffles those posts, takes one random image from each, and fills any remaining slots round-robin from posts with more images. Each piece holds project, post slug, title, and the item's `thumb` (or filename when it has none). It uses unseeded `random`. Tests assert properties (public only, images only, distinct posts, count), not order.

### Topic pieces
A topic page's pieces come straight from that project's `PostSummary` list, already filtered and newest first. A piece with a cover renders as a taped polaroid. A piece without one renders as a lined note card with the title in handwriting and no caption.

### Layout
- **Front page:** `loft.css` places pieces in hand-designed slots, 9 on desktop and a separate phone set under the existing `768px` breakpoint. Each slot has a base position and tilt. The contents card sits in a reserved top-left area on desktop.
- **Topic pages:** a flowing grid lays out any number of pieces, with per-piece tilt from `nth-child` rules.
- **Jitter:** in both modes `loft.js` adds small random tilt, offset and tape angle through CSS custom properties. The limits come from `LoftConfig` through `data-` attributes, as the gallery loader gets its stagger and retry settings. Pieces at index `home_collage_phone_count` or above carry a class that hides them on phones.

*Alternatives:* fully random positions (pieces overlap badly or leave holes), and server-side jitter as inline styles (breaks the no-inline-CSS rule).

### Contents card
- **Markup:** a `<nav>` holding a list of links. The current page is marked with `aria-current="page"` and a marker-pen highlight. Dotted leaders run between name and count.
- **Phones:** the card uses a `<details>`/`<summary>` element. It is folded by default and its summary names the current page, so it works without JavaScript and is keyboard-accessible. On desktop, CSS keeps it open and hides the summary's toggle.
- **New post:** the entry for logged-in users links to `loft.new_post`. Visitors get "pin your own" instead, which links to the create-account page with the new-post page as its return address, so they skip the "Log in required" error. Both account forms carry the return address in a hidden field, so it survives failed attempts, and the links between the two pages keep it too. Anyone's public gallery post can appear in the collage; the owner chose this over limiting it to trusted users.

### Separate sign-in and create-account pages
- **Two pages:** `login.html` and `register.html` extend `auth_base.html` and share the field macros in `auth_fields.html`. One form with two buttons left newcomers facing "Welcome Back" with no sign that they could just make up a username.
- **Mistakes:** a rejected registration renders the form again with status 400 instead of redirecting, which keeps the username without putting it in a URL or the session.
- **Characters:** registration checks the values as typed. `from_req` drops accented letters, so "José" would have silently become "Jos".
- **Rate limit:** the registration limit counts submissions only, not page views.

### Every Loft page sits on one board
`loft_shell.html` holds the board: the scrapbook wrapper, cutouts, contents card and a `board` block. `loft_scrapbook.html`, `loft_post.html`, `loft_new.html` and `loft_edit_gallery.html` extend it, and the folder-tree `loft_sidebar.html` with its CSS and JavaScript is deleted, so Loft has one navigation component. Gallery posts lay their taped polaroids straight onto the kraft. Raw posts and the forms sit on a taped paper sheet, because their own content brings its own layout. The contents card works out what to mark from the page: `topic` on topic pages (`aria-current="page"`), `project_name` on post and edit pages (`aria-current="true"`, since the card is not linking to the page itself), and the endpoint for the front page and new-post page. It counts "everything" itself, so views pass only `posts_by_project`. On wide screens the card is sticky, which needs `overflow: clip` rather than `hidden` on the board.

*Alternative:* keep the folder tree on post pages. Rejected: going from the collage to a post felt like switching sites, and on phones the expanded tree pushed the post below the fold.

### Thumbnails load through the gallery loader
The scrapbook container carries `data-gallery-loader` and the concurrency, stagger and retry attributes. Pieces use the tiny placeholder `src` with the real URL in `data-gallery-src`, as landing covers do today. This follows `UIUX.md`'s thumbnail-grid rule. The loader runs `gallery_image_concurrency` workers over one queue, each pausing `gallery_image_stagger_ms` after an image, so a screenful of pictures arrives in under a second while the request rate stays within `asset_rate_limit`. One worker, as before, took about two seconds just in pauses for the nine front-page pictures.

*Alternative:* cache the day's collage choice. Rejected: choosing and rendering take a few milliseconds; the wait was all in the loader.

### Cutouts are inline SVG and CSS animation
`loft_cutouts.html` holds one hidden `<svg>` with the kraft-grain filter and `<symbol>`s for the shapes (cat, butterfly, star, heart, house, cloud), placed with `<use>`. Each cutout is a string and a shape in a wrapper that swings around its top. Periods and delays vary through `nth-child`, and `:hover` and `:active` play a short nudge. `@media (prefers-reduced-motion: reduce)` stops it all. Cutouts are `aria-hidden` and not focusable. Phones show fewer.

*Alternative:* uploaded PNG cutouts. Rejected: SVG stays sharp, needs no assets and takes its texture from one filter.

### Handwritten font
Caveat joins the existing Google Fonts request in `root_base.html`. It is used for captions, note cards and the contents card. `UIUX.md` records it as the handwritten accent face.

### Configuration
`LoftConfig` gains `home_collage_count = 9` (one per desktop slot), `home_collage_phone_count = 5`, `scrapbook_max_tilt_deg`, `scrapbook_max_offset_px` and `gallery_image_concurrency = 4`.

## Risks / Trade-offs

- [The owner's bookmark of `/` now opens the public page] → `/apps` holds the launcher, and login without `next` lands there.
- [Links to `/loft/<topic>/` used to jump straight to the first post] → the topic page lists that post first, one tap away.
- [Random choice repeats pictures on reload when there are few public posts] → acceptable while choice is random; curation is a non-goal.
- [Animated cutouts cost CPU on low-end phones] → transform-only animations on few elements, fewer on phones, all stopped under reduced motion.
- [Absolute endpoints in shared Loft partials could break existing pages] → end-to-end tests render `/`, a topic page and a post page.

## Migration Plan

No data changes. Deploy as usual. Rolling back with the previous release restores `/` as the launcher and the `/loft` card list; `/apps` then returns 404.
