# Proposal

## Why

External apps are required dependencies today: `uv sync --locked` must fetch every one of them, and `blueprint_registration.py` imports INfer unconditionally. A checkout without access to a private external repository therefore can neither install nor start nabicat, and none of its tests run. nabicat should work with any set of external apps installed, including none.

## What Changes

- External apps move from the main dependencies into an optional `external` dependency group. `uv sync --locked` no longer fetches them; `uv sync --locked --group external` does. CI workflows and the server scripts install the group, so production is unchanged.
- `ConfigManager.external_apps` lists every external app as prefix → `module:attribute`. At startup nabicat mounts each one that is installed and logs `external_app.skipped` for each one that is not. An app that is installed but fails to import still stops startup.
- Tests for an external app skip when it is not installed. A new end-to-end test checks that a missing app is skipped and logged while the rest of the site serves.

## Capabilities

### Modified Capabilities

- `external-apps`: INfer is mounted at `/infer` when installed, and a missing external app no longer stops nabicat from starting.

## Impact

- **Code**: `web_app/config.py` (`external_apps` replaces `infer_url_prefix`), `web_app/blueprint_registration.py`.
- **Dependencies**: `pyproject.toml`/`uv.lock` move `infer` into the `external` group; the pinned commit is unchanged.
- **CI and server**: `cicd.yml`, `browser-tests.yml`, `update-ytdlp.yml`, `update_server.sh` and `setup_server.sh` add `--group external` to `uv sync`.
- **Docs**: the external-app section of `AGENTS.md`.
