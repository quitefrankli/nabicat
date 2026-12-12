# Tasks

## 1. Contract and mount

- [x] 1.1 Update the external-apps spec: per-app access (public or admin-only), state-changing routes for admin-only apps that bring their own CSRF protection, and JHunt at `/jhunt`.
- [x] 1.2 Add `jhunt_url_prefix = "/jhunt"` and a `jhunt_data_dir` property (`save_data_path / "jhunt"`) to `ConfigManager`.
- [x] 1.3 In `blueprint_registration.py`, when `jhunt` is importable: set `JHUNT_DATA_DIR` and `JHUNT_DEBUG` in `app.config`, gate the blueprint with `require_admin_blueprint`, exempt it from `CSRFProtect`, and register it at the prefix. Verify with the tests in 1.4.
- [x] 1.4 Tests (skipped when `jhunt` isn't installed): anonymous `GET /jhunt/` redirects to login; a non-admin is refused; an admin sees JHunt's own page with assets under `/jhunt/`; a POST without JHunt's header is refused even for an admin, and one with it succeeds without a nabicat CSRF token.
- [x] 1.5 Update the external-app contract in `AGENTS.md`.

## 2. Ship to production (deferred)

- [ ] 2.1 Push the new `jhunt` repository (new repo, or replace the legacy history in `quitefrankli/jhunt`), add `jhunt @ git+https://github.com/quitefrankli/jhunt` to `pyproject.toml`, `uv lock`, and make the import unconditional.
- [ ] 2.2 In `update_server.sh`, install and manage a `jhunt-worker.service` running `.venv/bin/jhunt worker --data-dir <jhunt_data_dir>` as the app user, restarted with nabicat on deploy and included in rollback.
- [ ] 2.3 Provide the worker's LLM credentials on the server (Claude CLI login or an Anthropic API key) and decide whether its data folder joins nabicat backups.
- [ ] 2.4 Confirm `https://nabicat.site/jhunt/` is admin-only after deployment.
