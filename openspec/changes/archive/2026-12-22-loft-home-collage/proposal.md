# Proposal

## Why

NabiCat's home page is an app launcher with build details, cache controls and account links. It is for the owner and friends, not for visitors. Loft is the part of the site meant for visitors, so it should be the first thing they see, with a warm, handmade welcome built from its own pictures. The apps must stay reachable and shareable as before.

## What Changes

- **BREAKING** `/` becomes Loft's front page instead of the app launcher. It is a scrapbook-style collage: pictures picked at random from public gallery posts, taped down at uneven angles, with cardboard cutouts dangling from a string. Tapping a picture opens its post.
- A handwritten "contents" index card is pinned on the collage. It lists "everything" and each topic with its post count, and a "new post" entry, which leads visitors to create an account first.
- **BREAKING** Choosing a topic opens `/loft/<topic>/`, the same scrapbook showing every post of that topic the viewer may see, newest first. Posts without a cover appear as handwritten note cards. This address used to jump to the topic's first post.
- **BREAKING** The Loft card list is removed. `/loft` redirects to `/`. Post pages stay under `/loft/<topic>/<post>/`.
- Post, new-post and edit pages sit on the same scrapbook board, with the contents card in place of the folder-tree sidebar, so moving from the collage to a post keeps one look. On post and edit pages the card marks the post's topic.
- Phones get their own collage layout with fewer pictures, and the contents card stays folded until opened.
- The app launcher, with build version, cache controls and account links, moves to `/apps`. The front page links to no app.
- Signing in and creating an account become two pages that link to each other. For visitors, "new post" opens the second.
- Logging in without a return address and being refused access to an app now lead to `/apps` instead of `/`. Logging out and deleting an account still lead to `/`.
- Every app keeps its own address. A shared link still opens the app, after logging in if needed.

## Capabilities

### New Capabilities
- `site-navigation`: the site's entry points: what `/` and `/apps` show, and where login, logout, account deletion and refused access lead.

### Modified Capabilities
- `loft-posts`: the landing page moves to `/` and becomes the home collage with a contents card. Topic pages replace the card list. New requirements cover which pictures the collage shows, the contents card, topic pages, phones and motion.

## Impact

- Routes: `web_routes.py` serves `/` from a Loft view and the launcher at `/apps`. `loft.index` redirects to `/`. `loft.view_project` renders the topic page instead of redirecting to the first post. Callers of the `home` endpoint (`account_api.py`, `blueprint_registration.py`, `ConfigManager.access_denied_redirect_endpoint`) are reviewed; the launcher-bound ones move to `apps`.
- Loft: `loft_index.html` is replaced by a scrapbook template with collage, contents-card and cutout partials. `DataInterface` gains a query for random public gallery images. `loft.css` and `loft.js` gain the collage, card, cutout and phone styles.
- Templates: `home.html` becomes the `/apps` template. `root_base.html` loads the Caveat font.
- Configuration: new `LoftConfig` constants for collage picture counts and jitter limits.
- Sitemap: lists `/apps` and each topic page, and drops `/loft`.
- Tests: tests of the launcher at `/`, the Loft card list at `/loft/`, and refused-access redirects to `/` move to their new addresses.
- No new dependencies, no data migration.
