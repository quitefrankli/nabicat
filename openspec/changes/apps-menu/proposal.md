# Proposal

## Why

Switching apps means going through Loft, and only admins get a link to `/apps`. App pages show neither who is signed in nor a way to sign in. Loft readers who create an account land on the app launcher, and the create-account page is only linked from the login page.

## What Changes

- Every page has the same navbar controls. Signed-in users get a menu of their apps and a link to their account; visitors get "Log in" and "Create account", and no sign of the apps.
- Signing in or creating an account from the navbar returns to the page being read.
- `/apps` leaves the sitemap. It still works for anyone with the address.
- Every account sees the same apps, apart from admin apps; there is no per-account access.

## Capabilities

### New Capabilities
<!-- none -->

### Modified Capabilities
- `site-navigation`: account controls and an apps menu on every page. Builds on the completed `account-page` change, which must be archived first.

## Impact

- `web_app/config.py` (one list of apps for the launcher and the menu), `web_app/web_routes.py`, the shared templates and styles, `web_app/loft/templates/loft_base.html`.
