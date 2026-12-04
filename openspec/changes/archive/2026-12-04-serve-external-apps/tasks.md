# Tasks

## 1. INfer package meets the external-app contract (infer repository)

- [x] 1.1 Through an OpenSpec change in `~/projects/infer`, make the changes below and push them to infer's `main`: replace FastAPI with a Flask `Blueprint` exported as `infer.web:blueprint`, with no `url_prefix`, its own static folder and a loose `flask>=3.1` dependency; build every internal URL with `url_for` (stylesheets, `showcase.js`, switcher `action` and reset link); remove `py-modules = ["main"]`; keep `.venv/bin/infer` as a standalone Flask dev app on port 8000. Verify: `.venv/bin/infer` serves the page at `/` with variant switching working, and a throwaway Flask app that registers the blueprint at `/x` serves `/x/` with every asset and link under `/x/`.

## 2. Private dependency installation

- [x] 2.1 Add `infer @ git+https://github.com/quitefrankli/infer` to `pyproject.toml` and run `uv lock`. Verify that `uv sync --locked` succeeds in the dev checkout and that `uv run --locked python -c "import infer.web"` works.
- [x] 2.2 In `cicd.yml` (pytest and deploy jobs), `browser-tests.yml` and `update-ytdlp.yml`, add the `GIT_CONFIG_COUNT`/`KEY_0`/`VALUE_0` rewrite from `secrets.PRIVATE_DEPS_TOKEN` as step-level `env` on every step that runs `uv sync` or `uv lock`, and on no other step. Verify: a pushed branch's Tests workflow passes its install step, and `grep` shows the token referenced only on those steps.
- [x] 2.3 In `update_server.sh` and `setup_server.sh`, read `PRIVATE_DEPS_TOKEN` from the checkout's `.env` and apply the same rewrite only around each `uv sync` call, including the rollback path. Fail with a clear message if the key is missing. Verify with `bash -n` on both scripts and by running the install function's `uv sync --locked --no-dev` against a scratch checkout with a test `.env`.
- [x] 2.4 Manually add `PRIVATE_DEPS_TOKEN` to the production checkout's `.env` (`~/nabicat/.env`) and to the local `.env` that `setup_server.sh` copies, after confirming that the `generic-readonly` token grants Contents read-only on `infer`. Verify on the server: `git ls-remote https://github.com/quitefrankli/infer`, run with the rewrite set, lists refs.

## 3. Mount INfer

- [x] 3.1 Add `infer_url_prefix = "/infer"` to `ConfigManager`, then import `infer.web.blueprint` in `blueprint_registration.py` and register it with that prefix, adding no login gate. Verify with the end-to-end test in 3.2.
- [x] 3.2 Add an end-to-end test using the app test client, anonymous and with debug auto-login off. It checks that `GET /infer/` returns 200 with the INfer page; that the body has no nabicat navbar or nabicat static references; that every stylesheet and script URL in the page is under `/infer/` and returns 200; that the switcher form's action is under `/infer/`; and that `request.completed` is logged with `app=infer`. Verify with `uv run --locked pytest tests/unit -q -m "not ffmpeg" -k infer`.
- [x] 3.3 Document the external-app contract (blueprint export, host-chosen prefix, `url_for`-only links, no `web_app` imports, namespaced templates, loose Flask range, no state-changing routes) and the bump procedure (`uv lock --upgrade-package infer`, then a normal deploy) in `AGENTS.md`. Verify that the documented bump command runs cleanly in the dev checkout.

## 4. Integration

- [x] 4.1 Run the development checkout as the debug server on port 12345 (checking for an existing one first, with debug data and a separate `REDIS_URL`), open `/infer/` in a browser, and confirm that the page, assets, scroll showcase and variant switcher work with no nabicat UI on a phone-sized and a desktop viewport.
- [x] 4.2 After deployment, confirm `https://nabicat.site/infer/` serves the pinned INfer version while logged out, and that the health endpoint reports the deployed commit.

## Workflow follow-up

- Archive the change after deployment is verified.
