# Tasks

## 1. Launcher moves to /apps

- [x] 1.1 Add the `apps` endpoint at `/apps` rendering the launcher (`home.html` renamed `apps.html`). Point login-without-`next`, registration and revoke at `apps`, and set `ConfigManager.access_denied_redirect_endpoint = "apps"`. Leave logout, account deletion, `error.html` and `encryption_locked.html` on `home`. Verify by moving the build-version tests in `test_deployment.py` and the launcher tests in `test_web_app.py` from `/` to `/apps`, and the expected redirect in `test_restricted_app_redirects.py` to `/apps`.
- [x] 1.2 Add an end-to-end `tests/unit/test_site_navigation.py`. With a logged-out client: open `/tubio`, log in and land on `/tubio`; log in from `/account/login` with no `next` and land on `/apps`; log out and land on `/?clear_cache=1`. Also check that `/apps` lists admin apps only for admins. Verify with `uv run --locked pytest tests/unit/test_site_navigation.py -q`.

## 2. Collage data

- [x] 2.1 Add `LoftConfig` constants `home_collage_count`, `home_collage_phone_count`, `scrapbook_max_tilt_deg` and `scrapbook_max_offset_px`. Verify with `uv run --locked pytest tests/unit/test_config.py -q`.
- [x] 2.2 Implement `DataInterface.get_home_collage(count)`: public gallery posts only, image items only, one image per post before any post repeats, thumbnail with full-file fallback. Verify with a test in `tests/unit/loft/` that builds public, unlisted and restricted posts plus a video-only post, and asserts that only public image thumbnails come back, from distinct posts, capped at `count`.

## 3. Scrapbook pages

- [x] 3.1 Switch Loft templates reachable from the scrapbook to absolute endpoints (`loft.view_post`, `loft.post_asset`, `loft.new_post`, `loft.view_project`), so they render outside the blueprint. Verify with the existing loft route tests: `uv run --locked pytest tests/unit/loft -q -m "not ffmpeg"`.
- [x] 3.2 Add `render_scrapbook(*, topic)` and the templates `loft_scrapbook.html`, `loft_contents.html`, `loft_pieces.html` and `loft_cutouts.html`: collage or topic pieces, contents card with counts, current-page mark and new-post entry, note cards for posts without a cover, and the empty-front-page note. Serve `/` (`home`) and `/loft/<topic>/` (`loft.view_project`, keeping the same-named-post fallback and returning 404 for topics with no listed post) from it. Redirect `loft.index` to `/`, point `/hammock` at `/`, and delete `loft_index.html`. Verify by rewriting the landing assertions in `tests/unit/loft/test_gallery_routes.py` against a topic page (newest first, lazily loaded covers, raw note card), and by an end-to-end test that `/` shows no app or login link, shows only public images to an admin, and lists topics with the counts each viewer is allowed to see.
- [x] 3.3 Update the sitemap to list `/`, `/apps` and each public topic page, and drop `/loft`. Verify with the updated `tests/unit/test_seo.py`.

## 4. Look and motion

- [x] 4.1 Add Caveat to the Google Fonts request in `root_base.html` and record it in `UIUX.md` as the handwritten accent face. Verify that `/` renders captions in Caveat on the debug server.
- [ ] 4.2 Style the scrapbook in `loft.css`: kraft paper, taped polaroids, note cards, the contents card (open on desktop, a folded `<details>` on phones), desktop front-page slots, the phone layout with pieces past the phone count hidden, the topic-page flowing grid, cutouts with swing and nudge animations, and `prefers-reduced-motion`. Verify at 375px and desktop widths in Chrome, Firefox and iOS Safari on the debug server: no sideways scroll, reduced motion holds still, every piece and topic link works by keyboard and touch.
- [x] 4.3 Add jitter to `loft.js`: random tilt, offset and tape angle within the `data-` limits from `LoftConfig`, applied as CSS custom properties. Reuse the gallery loader for piece thumbnails. Verify on the debug server that each reload rearranges the pieces slightly and that thumbnails load with stagger and retry.
- [x] 4.4 Update `web_app/loft/README.md` with the scrapbook templates, the collage data method and the cutout and jitter implementation, without repeating the spec. Verify the README matches the code.

## 5. Integration

- [x] 5.1 Run `uv run --locked pytest tests/unit -q -m "not ffmpeg"` and fix any failures. On the debug server, walk through `/`, a topic page, a post, `/loft`, `/apps`, login, logout and an admin-only app as anonymous, regular and admin users.

## 6. One board for every Loft page

- [x] 6.1 Add `loft_shell.html` and make the scrapbook, post, new-post and edit pages extend it. Mark the post's topic on the contents card, put raw posts and forms on paper sheets, restyle the gallery header and older/newer links in the scrapbook style, and delete `loft_sidebar.html` with its CSS and JavaScript. Verify on the debug server at desktop and 375px widths with real Loft data, and that the contents card stays in view while scrolling a long gallery.
- [x] 6.2 Load lazy thumbnails with `gallery_image_concurrency` workers. Verify on the debug server that the front-page pictures load in under a second and that tests asserting the post page's contents card pass.

## 7. Inviting visitors to post

- [x] 7.1 Show "pin your own" on the contents card to visitors, leading through login or registration to the new-post page, and keep the return address through registration and failed attempts. Verify with an end-to-end test that a newcomer reaches the new-post page and that off-site return addresses are ignored.
- [x] 7.2 Split signing in and creating an account into two linked pages, with the character rule, password reminder and "Show" button, and keep the username after a rejected registration. Verify with the same end-to-end test, the UI tests that register, and a walkthrough at desktop and 375px widths.

## Workflow follow-up

- Archive the change after review, syncing `site-navigation` and `loft-posts` into `openspec/specs/`.
