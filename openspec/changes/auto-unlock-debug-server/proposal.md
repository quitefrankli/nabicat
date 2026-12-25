# Proposal

## Why

The debug server holds only local test data, yet Todoist, Metrics, Tubio and File Store stay locked until someone creates a keyring and enters its passphrase, again after every code reload.

## What Changes

- The debug server creates its keyring if there is none and unlocks itself at startup, using a fixed passphrase that is not secret.
- A debug keyring created with another passphrase is left alone and still needs a manual unlock.
- Debug data stays encrypted. Storing it in plaintext was rejected: every encrypted store would need a second code path that production never runs.

## Capabilities

### New Capabilities
<!-- none -->

### Modified Capabilities
- `data-encryption`: the debug server no longer starts locked. Production is unchanged.

## Impact

- `web_app/encryption/debug_keyholder.py`, `web_app/__main__.py`, `web_app/config.py`, and the browser-test server, which shares the same startup.
