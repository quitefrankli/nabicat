# Design

## Context

- nabicat is a single Flask app behind gunicorn and nginx, made of subapp blueprints registered in `web_app/blueprint_registration.py`. Site-wide hooks in `web_routes.py` provide scanner filtering, request logging (the app name comes from the blueprint name) and cache headers. Flask-Limiter applies a default per-IP limit. The `url_defaults` hook in `app.py` adds `?v=<deployed commit>` to every `.static` URL.
- INfer (`~/projects/infer`, private repo `quitefrankli/infer`) is a FastAPI app with one GET route that assembles HTML from section files, plus a `/static` mount. It hardcodes `/static/...` and `/` in its HTML and installs a stray top-level `main` module.
- nabicat's repo is public. `uv sync --locked` runs in `cicd.yml` (pytest and deploy jobs), `browser-tests.yml`, `update-ytdlp.yml` and the server scripts. The repo secret `PRIVATE_DEPS_TOKEN` (a read-only fine-grained token) exists but nothing uses it yet. Development machines authenticate to GitHub over https through `gh auth git-credential`.

## Goals / Non-Goals

**Goals:**
- A small, explicit contract that lets any package we own be mounted the same way as a subapp.
- No restrictions on an external app's UI.
- One install path (`uv sync --locked`) everywhere, so CI tests what production runs.

**Non-Goals:**
- Separate domains, processes or services for external apps.
- External apps with state-changing routes. They cannot call `log_event`, so they cannot meet nabicat's audit rules. If one is ever needed, it needs its own design (for example, nabicat passing it a logger).
- Login-gated external apps. Gating can reuse `require_login_blueprint` later if needed.
- Turning off the INfer section-variant switcher in production. It stays for now.

## Decisions

### External app contract: a Flask Blueprint
An external package exports a `flask.Blueprint` at a documented attribute (`infer.web:blueprint`). The contract is:

- The blueprint sets no `url_prefix`; the host chooses it at registration.
- It builds every internal URL with `url_for` (`.static`, its own endpoints), so it works under any prefix. Asset paths built in Python go through `url_for` at request time.
- It owns its templates and static files and never extends or imports anything from `web_app`. If it uses Jinja, its templates live under `templates/<package>/` so they cannot collide with nabicat's names in Flask's shared template loader.
- It depends on `flask>=3.1` without pinning it, so nabicat's pin decides the version.
- For standalone development it ships a tiny Flask app that registers the same blueprint at `/` (INfer keeps `.venv/bin/infer` on port 8000).

Alternatives considered:
- *Mounting a WSGI/ASGI app with `DispatcherMiddleware`*: allows any framework, but bypasses nabicat's request logging and rate limiting, and FastAPI would need an ASGI→WSGI adapter in nabicat's lockfile.
- *Content-only API (`render()` plus a static directory) with routes written in nabicat*: splits each app's behaviour across two repos and doesn't generalise to apps with several routes.
- *A separate process with its own nginx `server` block*: the cleanest isolation, but the user chose to keep the nabicat domain and to consume apps as packages.

### Registration: explicit imports, prefix in config
`blueprint_registration.py` imports `infer.web.blueprint` and registers it with `url_prefix=ConfigManager().infer_url_prefix` (`"/infer"`). Each external app gets one import and one config constant. With a single app, a dynamic plugin registry or entry-point discovery would be indirection with no benefit. The blueprint name `infer` makes request logs report `app=infer` with no extra code.

The `.static` cache-busting hook adds nabicat's deployed commit to the app's asset URLs. Each INfer bump is a nabicat commit, so the cache key changes whenever INfer changes.

### Dependency: unpinned git URL, version pinned by the lockfile
`pyproject.toml` declares `infer @ git+https://github.com/quitefrankli/infer`. `uv.lock` records the exact commit. To bump: `uv lock --upgrade-package infer`, commit, then deploy as usual. Using https rather than ssh lets one credential mechanism serve CI, the server and developers (`gh` credential helper).

### Credentials: scoped git config through environment variables
uv fetches git dependencies with the system `git`. Wherever uv syncs or locks without the developer's own credentials, the command's environment supplies a URL rewrite:

```
GIT_CONFIG_COUNT=1
GIT_CONFIG_KEY_0=url.https://x-access-token:<token>@github.com/quitefrankli/.insteadOf
GIT_CONFIG_VALUE_0=https://github.com/quitefrankli/
```

- **CI**: set only on the steps that run `uv sync`/`uv lock`, from `secrets.PRIVATE_DEPS_TOKEN`, never at job level, so test and deploy steps never see the token.
- **Server**: `PRIVATE_DEPS_TOKEN` lives in the checkout's `.env` (the file `web_app/config.py` loads, and the server's single secrets file). `update_server.sh` and `setup_server.sh` read that one key and apply the rewrite only around their `uv sync` calls, including the one that runs during rollback.

Nothing writes the token into `~/.gitconfig` or a credential store, so it never persists outside the secrets file. The rewrite covers the whole `quitefrankli/` owner, so future external apps only need their repo added to the token. Fetching public repos under that owner (nabicat itself) is unaffected, because fine-grained tokens can always read public repositories.

Alternative considered: making external apps an optional dependency group that only the server installs. CI would never test the mount, and registration would need import-if-available branches.

## Risks / Trade-offs

- [The token expires or loses access → every CI job and deploy fails at install] → Deployment's existing verification and rollback keep production on the previous commit. The failure shows up at the install step, and the fix is rotating the token in GitHub and the server's `.env`.
- [Fork pull requests get no secrets → their CI can't install dependencies] → Accepted; this is a solo repository.
- [The public `uv.lock` reveals the private repo's name and pinned commit] → Accepted by the user; contents stay private.
- [Flask's shared template loader or the default rate limit could conflict with an external app] → Template namespacing is part of the contract. INfer uses no Jinja templates today. The default rate limit applies to external apps exactly as it applies to subapps.
- [An external package pulls dependencies into nabicat's environment] → The contract asks for loose version ranges. `uv lock` fails on conflicts before anything is deployed.

## Migration Plan

1. Land the INfer repository change (Flask blueprint, prefix-aware URLs, no stray `main` module) and push it.
2. Add `PRIVATE_DEPS_TOKEN` to the production checkout's `.env`, and confirm the token's access includes `infer` with Contents read-only.
3. Land the nabicat change (dependency, registration, CI and server token plumbing) and deploy. If install or health checks fail, the deployment rolls back as usual.

Rollback: revert the nabicat commit and deploy. The token in `.env` is harmless when unused.
