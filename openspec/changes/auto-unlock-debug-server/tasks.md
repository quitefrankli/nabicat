# Tasks

- [x] 1.1 Start the debug key-holder unlocked, creating the keyring when missing and refusing to run outside debug mode. Verify with `uv run --locked pytest tests/unit/encryption/test_debug_keyholder.py -q`, and by opening File Store on the debug server without entering a passphrase.
- [x] 1.2 Use the same startup in `tests/server_fixture.py`, and update the key-holder guidance in `AGENTS.md`. Verify with the File Store UI tests.
