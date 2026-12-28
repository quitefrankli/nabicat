# Proposal

## Why

The front page shows no sign of who is logged in and offers no way to log in. Account actions sit in a row of small links under the app launcher, and a password cannot be changed at all.

## What Changes

- The navbar of every Loft page offers login, or links an account icon and username to `/accounts`. Admins also get a link to `/apps`.
- A new `/accounts` page holds logout, revoking connected-assistant access and account deletion. They leave the launcher, which links to the page instead.
- Users can change their password there. It ends their other browser sessions, but not connected assistants or API tokens.

## Capabilities

### New Capabilities
<!-- none -->

### Modified Capabilities
- `site-navigation`: adds the navbar account controls, the account page and changing the password; the front page may link to the launcher, but still to no individual app.

## Impact

- `web_app/account_api.py`, `web_app/web_routes.py`, `web_app/auth.py`, `web_app/users.py` (a session version stored per user), and the shared templates and styles.
