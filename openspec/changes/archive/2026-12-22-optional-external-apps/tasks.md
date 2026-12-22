# Tasks

## 1. Optional installation

- [x] 1.1 Move `infer` from `[project] dependencies` into a new `external` dependency group and run `uv lock`. Verify that, with GitHub unreachable and an empty uv cache, `uv sync --locked` and `uv sync --locked --no-dev` succeed and `--group external` fails.
- [x] 1.2 Add `--group external` to every `uv sync` in `cicd.yml`, `browser-tests.yml`, `update-ytdlp.yml`, `update_server.sh` and `setup_server.sh`, and to the commands `test_uv_deployment.py` expects. Verify with `bash -n` on both scripts and `pytest tests/unit/test_uv_deployment.py`.

## 2. Optional registration

- [x] 2.1 Replace `infer_url_prefix` with `ConfigManager.external_apps` (prefix → `module:attribute`) and mount each installed app in `blueprint_registration.py`, logging `external_app.skipped` for a missing top-level package and re-raising any other import error.
- [x] 2.2 Make the INfer test skip when `infer.web` is not installed, and add an end-to-end test that a configured but missing app is skipped, logged, returns 404 under its prefix, and leaves other pages serving. Verify the unit suite passes both with and without the `external` group installed.
- [x] 2.3 Document the `external` group, `ConfigManager.external_apps` and the importorskip convention in `AGENTS.md`.

## 3. Integration

- [ ] 3.1 After deployment, confirm `https://nabicat.site/infer/` still serves the pinned INfer version, then archive this change.
