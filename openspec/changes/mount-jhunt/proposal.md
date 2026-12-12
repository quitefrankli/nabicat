# Proposal

## Why

JHunt, the job-hunting assistant, is being rebuilt from scratch as an external app in its own repository (`quitefrankli/jhunt`), following the INfer pattern. The old split had a local backend reached over an SSH reverse tunnel with a pairing script, plus a `/jhunt-ui` panel inside nabicat. The rebuild removes both. The external-app contract currently requires every external app to be public and read-only. JHunt holds one person's job search and changes state (criteria, searches, pipeline stages), so it has to be admin-only and accept writes.

## What Changes

- An external app is either **public** (INfer) or **admin-only** (JHunt). nabicat applies its existing admin gate to an admin-only app's blueprint; the app itself stays unaware of nabicat accounts.
- An admin-only external app may have **state-changing routes**. It protects them against cross-site requests itself (JHunt requires a custom request header and a same-site Origin), so nabicat exempts that blueprint from its own form-token CSRF check. The app logs its own state changes; nabicat keeps logging request start and completion with the app's name.
- JHunt is mounted at `/jhunt`. Its data lives in a `jhunt` folder under nabicat's data folder, so debug and production stay separate. nabicat tells the blueprint that folder and whether debug mode is on.
- JHunt's slow work (searches, LLM calls) runs in its own `jhunt worker` process, never inside gunicorn workers. For now that worker runs only alongside local debug servers. Running it in production, and pinning the package, are deferred (see tasks).

## Capabilities

### Modified Capabilities

- `external-apps`: access is per app (public or admin-only); admin-only apps may change state under their own CSRF protection; JHunt is mounted at `/jhunt`.

## Impact

- **Code**: `web_app/blueprint_registration.py` (mount JHunt behind the admin gate, CSRF exemption, data folder), `web_app/config.py` (prefix and data folder).
- **Dependencies**: none yet. Until the new `jhunt` repository is pushed and pinned, JHunt is mounted only when the package is installed in the environment (local development installs it editable from `../jhunt`).
- **Docs**: `AGENTS.md` external-app contract.
- **Server**: none in this change.
