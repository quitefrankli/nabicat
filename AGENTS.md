* Prioritise simple, clear designs and clean, maintainable code. Do not knowingly
  introduce avoidable complexity, duplication, weak abstractions, shortcuts, or
  technical debt. If a requested change appears to require a material reduction
  in design or code quality, stop before making that compromise, explain the
  trade-off, and ask the user for explicit approval.

* Git commits: only commit code when explicitly told to. Commit messages must be descriptive; small changes can use a one-line message, but larger changes need multiple lines or a short paragraph explaining what changed and why.

* Don't add any documentation files unless explicitly asked to.

* DO NOT write superfluous tests (ie. constructors), prefer fewer but higher quality tests, the more end-2-end the better

* Constants belong in `config.py`: any named constant (limits, counts, timeouts, feature flags, model names, etc.) must be defined as an attribute of `ConfigManager` in `web_app/config.py`, not hardcoded at call sites.

* Python environments and dependencies:
    - Use uv with the pinned Python in `.python-version`. `pyproject.toml` and `uv.lock` are the dependency sources of truth; keep them in sync when changing dependencies.
    - Use `uv sync --locked` and `uv run --locked ...` in the development checkout. Add test/development tools to the `dev` dependency group. Do not use a global Python environment, pip installs, or Conda/Miniforge for this project.
    - Production (`/srv/nabicat`, symlinked as `~/nabicat`; runs as the unprivileged `nabi` user with data in `/home/nabi/.nabicat`) and development (`~/dev/nabicat`) have separate `.venv` directories. Never synchronize or modify the running production environment manually. `update_server.sh` installs with `uv sync --locked --no-dev`, stops services before replacing dependencies, and handles rollback.
    - For unit tests, use `uv run --locked pytest tests/unit -q -m "not ffmpeg"`. Tests must provide their own configuration and use isolated temporary data and fake Redis; no externally set `FLASK_SECRET_KEY` should be required.

* A debug server may run on the production host using a separate port, normally 12345. Check for an existing server first. Use the development checkout and environment, debug data under `~/.nabicat_debug/...`, and a separate `REDIS_URL`; `--debug` does not isolate Redis automatically.

* Production resource safety: a separate debug/test web app is permitted as described above. Keep its resource use modest, reuse existing diagnostics, and keep tests and investigative commands narrowly scoped. Avoid full test suites, large generated media/transcodes, load tests, or other resource-intensive work unless explicitly requested.

* LLM features call `web_app.llm.complete` with a provider-neutral `LLMRequest` (capability tier, not model name). Never import a specific provider or branch on `api_source` outside `web_app/llm/`.

* Logging and auditability:
    - Emit application logs through `web_app.logging_utils.log_event`; do not call `logging.debug/info/warning/error/exception/critical/log` directly.
    - Every event must have a stable dotted event name and the owning subapp in `app`. `log_event` always includes `app`, `ip`, and `user` (nullable), and automatically adds the request correlation ID when called during a request.
    - Every state-changing route must log its outcome: success, handled rejection, and handled failure. Include stable resource IDs, status/reason codes, and useful counts, but do not log request bodies, credentials, tokens, cookies, card data, prompts, free-form user content, or other secrets.
    - When catching an exception instead of re-raising it, log the handled failure with `exc_info` and `error_type`. Background work must pass the initiating user when known and include its durable correlation key (for example `run_id`, `batch_id`, or `job_id`).
    - Generic request start/completion/exception events are provided centrally. Do not add redundant “request received” messages in individual routes; add semantic operation events that explain what the request actually changed.

* GitHub Actions intentionally does not install FFmpeg to keep CI fast. Mark every test that requires or invokes `ffmpeg` or `ffprobe` with `@pytest.mark.ffmpeg`; the CI workflow excludes these tests with `-m "not ffmpeg"`. Prefer mocked media commands for non-transcoding behavior where practical.

* Project Architecture:
    - this project contains a collection of smaller subapps/subpages under web_app/ all of which share a similar ui/ux theme and share the same domain and host
    - Each subapp is a Flask Blueprint with its own templates/ and static/ folders
    - Before changing a subapp, read and follow the app-specific instructions in that subapp's `README.md`
    - CSS and JS must live in the subapp's static/ folder (e.g. `metrics/static/style.css`), never inline in HTML templates
    - Link them via `{% block scripts %}` using `url_for('.static', filename='...')`

* External apps (web apps in their own repositories, installed as locked git dependencies; currently INfer at `/infer`, public, and JHunt at `/jhunt`, admin-only):
    - The package exports a Flask `Blueprint` (e.g. `infer.web:blueprint`) with no `url_prefix`; nabicat imports it in `web_app/external_apps.py` and registers it under a prefix defined in `ConfigManager`. Gates (admin, CSRF exemption) are applied there once at import, never per app build.
    - The package owns its UI and never imports from `web_app` or extends nabicat templates. It builds every internal URL with `url_for` so it works under any prefix, keeps Jinja templates (if any) under `templates/<package>/`, registers no app-wide Jinja filters or globals, and depends on a loose `flask>=3.1` range.
    - Public apps have no state-changing routes. Admin-only apps may, if they protect them against cross-site requests themselves (nabicat then exempts the blueprint from `CSRFProtect`) and record their own state changes; the logging rules above don't reach into their code. Their settings come through `app.config` (e.g. `JHUNT_DATA_DIR`), never through `web_app` imports.
    - JHunt is not pinned yet: it's mounted only when the `jhunt` package is installed (locally: `uv run --with-editable ../jhunt ...`, which leaves the project environment untouched). Its slow work runs in a separate `jhunt worker --data-dir <ConfigManager().jhunt_data_dir>` process; see the `mount-jhunt` OpenSpec change for what's left before production.
    - Private repos are fetched over https. Locally your `gh` git credentials are used; CI steps and the server scripts pass `PRIVATE_DEPS_TOKEN` (an Actions secret / the server's `.env`) to git via `GIT_CONFIG_*` env vars on `uv sync`/`uv lock` only. Never put the token anywhere else.
    - To ship a new version of an external app: `uv lock --upgrade-package <package>`, commit `uv.lock`, then deploy as usual. Pushes to the app's own repo never reach production by themselves.

* Before changing UI/UX, read and follow the general instructions in `UIUX.md` as well as the relevant subapp's `README.md`.

* Required behaviour is specified in `openspec/specs/<capability>/spec.md`. Before changing behaviour that a spec covers, read it; keep it true by updating it through an OpenSpec change. Subapp READMEs and `UIUX.md` hold implementation guidance only and must not repeat what a spec states.

* start every new session with "AGENTS.md read!"

## Concurrency & multi-worker (Redis)

The app runs under gunicorn with multiple sync worker **processes** (`-w`, set via `WORKERS` in `update_server.sh`, default 4). Each worker is a separate OS process, so anything that must be shared across requests lives in **Redis**, not module-level globals. Redis is a hard runtime dependency (`redis_url` in `ConfigManager`, default `redis://127.0.0.1:6379/0`); `update_server.sh` installs/enables `redis-server`, and `ensure_local_redis()` auto-starts one for local `uv run --locked python -m web_app` runs.

- **`web_app/redis_client.py`** is the hub: `get_redis()` (process-cached client) and `rmw_lock(name)` (the distributed mutex).
- **Rate limiter** (`helpers.py`) and **ephemeral RSA handshake keys** are Redis-backed so limits and the handshake work across workers. Sessions are signed cookies (stateless — fine). Subapp state that must cross worker boundaries must also use Redis.

### rmw_lock + edit_model (the read-modify-write pattern)

JSON data files are read → mutated → written back within a request. Two workers doing this concurrently would clobber each other (last-write-wins). The fix is a **path-keyed distributed lock** that wraps the whole load→mutate→save span:

- **`rmw_lock(name)`** (`redis_client.py`) — a context manager implemented with `SET NX EX` + a token-checked release (works on real Redis *and* fakeredis, which has no Lua scripting). It is **reentrant per-thread** (a request is one thread), so a caller can wrap a span whose inner save re-locks the same name without deadlocking. Hold times are bounded by `rmw_lock_timeout_s` (auto-expire if a holder crashes) and `rmw_lock_blocking_timeout_s` (raise rather than hang forever). **Never hold the lock across slow I/O** (uploads, ffmpeg transcodes) — do the heavy work first, then lock only the metadata mutation.
- **`DataInterface.edit_model(path, Model)`** (`data_interface.py`) is the preferred API and wraps `rmw_lock` for you: it derives the lock name from the file path, loads the model *inside* the lock, yields it for mutation, and saves on clean exit — **only if the serialized model actually changed** (no-op edits skip the write). An exception in the block discards the mutation. This bundles the three things manual locking gets wrong: forgetting to lock, locking the save but not the read, and inconsistent lock names.
- Every data-writing subapp exposes a typed thin wrapper over `edit_model`; see its README for the wrapper name. Use these for **all writes**; use plain load/get methods only for read-only paths. Do **not** call bare save methods for read-modify-write.
- **Gotcha — no nested `edit_*` on the same file**: a nested call re-loads from disk and would miss the outer block's uncommitted mutations. Mutate the already-yielded model directly instead of calling another `edit_*`/`write_*` inside the block.
- On-disk formats are preserved by Pydantic field aliases + `serialize_by_alias=True` (e.g. `User.id` ↔ `username`, `PostMeta.template_data` ↔ `template-data`), so no data migration was needed.

## Encrypted data stores

Which data is encrypted at rest, and how locking behaves, is specified in `openspec/specs/data-encryption/spec.md`.

- Every data interface declares `data_class` (`DataClass.ENCRYPTED` or `DataClass.UNENCRYPTED`, the default). `load_model` and `_save_model` encrypt and decrypt encrypted stores through the key-holder (`web_app/encryption/`), so encrypted stores must go through them: never read or write their files directly, and never cache their contents in plaintext (seal anything cached with `web_app.encryption.client.encrypt`).
- Encrypted stores raise `EncryptedDataLocked` while the server is locked. App-wide handlers turn it into the locked page or a 503; JSON APIs map it to their own error shape.
- The key-holder runs as `nabicat-keyholder.service`; the debug server runs its own in-process. Manage the passphrase with the `keyring` command (`init`, `change-passphrase`, `unlock`; add `--debug` for the debug data root): `uv run --locked keyring` in development, but `.venv/bin/keyring` on the production host, because `uv run` would sync the running environment. Keep an offline copy of the passphrase: without it, encrypted data and every backup of it are unrecoverable.
