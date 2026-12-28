# Proposal

## Why

Apps added to an iPhone home screen show a letter tile instead of an icon, so Todoist and Tubio look the same. The only icon offered is the wide, transparent NabiCat logo, which iOS appears to reject.

## What Changes

- NabiCat, File Store, Metrics, Todoist and Tubio each get a square, opaque home screen icon.
- Each of them gets a web manifest with its name, icon and start page. NabiCat's has no start page, so its icon keeps opening the page it was added from.
- Out of scope: push notifications, loading pages offline and the session length.

## Capabilities

### New Capabilities
<!-- none -->

### Modified Capabilities
- `ui-platform-support`: adds what an app added to a home screen looks like and opens.

## Impact

- `web_app/config.py`, `web_app/web_routes.py` (a public manifest route), `web_app/templates/root_base.html` and icons in `web_app/static/home-screen/`.
- Icons already on a home screen must be removed and added again.
