# Proposal

## Why

We want to serve web apps that live in their own repositories, starting with the INfer landing page (`quitefrankli/infer`, private), from nabicat's existing host and domain. Today nabicat can only serve pages that belong to its own subapps, and those share nabicat's navbar and theme, or static Loft raw-post uploads. Neither fits an independently developed app with its own server-side behaviour and its own look.

## What Changes

- nabicat can mount **external apps**: Python packages from other repositories that expose a Flask Blueprint. Each one is installed as a normal locked dependency and served under its own URL prefix.
- External apps own their whole UI. Their pages carry no nabicat navbar, theme, styles or scripts. They still go through nabicat's site-wide request handling (request logging, rate limiting, scanner filtering).
- The first external app is INfer, mounted at `/infer` and reachable without login.
- Private dependency access: every `uv sync`/`uv lock` in CI and on the server authenticates to GitHub with the existing `PRIVATE_DEPS_TOKEN`, a read-only fine-grained token. Development checkouts use the developer's own GitHub credentials.
- Prerequisite in the infer repository (done through its own change there): replace FastAPI with a Flask Blueprint plus a small standalone dev app, make every internal link prefix-aware, and stop installing the stray top-level `main` module.

## Capabilities

### New Capabilities

- `external-apps`: serving apps that are maintained in separate repositories under nabicat URL prefixes, with UI they own, public access and versions pinned by nabicat deployments.

### Modified Capabilities

None. Deployments keep their existing triggers, verification and rollback; an install failure in a private dependency is handled like any other failed deployment.

## Impact

- **Code**: `web_app/blueprint_registration.py` (registers external blueprints), `web_app/config.py` (mount prefix).
- **Dependencies**: `pyproject.toml`/`uv.lock` gain `infer @ git+https://github.com/quitefrankli/infer`. The public lockfile reveals the private repository's name and pinned commit, but not its contents.
- **CI**: `cicd.yml` (pytest and deploy jobs), `browser-tests.yml` and `update-ytdlp.yml` supply the token to their install and lock steps.
- **Server**: `update_server.sh` and `setup_server.sh` supply the token, read from the server's `.env`, to `uv sync`.
- **Docs**: `AGENTS.md` gains the external-app contract and how to bump an external app's version.
- **Out of nabicat**: the infer repository change described above must land first.
