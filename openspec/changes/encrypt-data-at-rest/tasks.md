# Tasks

## 1. Cipher and keyring

- [x] 1.1 Add the encryption constants to `ConfigManager`: Argon2id parameters, keyring filename, socket paths for production and debug, frame size limit, unlock rate limit and client timeout. Verify the app loads and the unit tests pass.
- [x] 1.2 Implement `web_app/encryption/cipher.py`: the `NCP1` file format with store-relative associated data, and keyring create, unwrap and re-wrap with Argon2id and AES-GCM. Verify with unit tests for: round trip, tamper detection, copying a file to another path, rejecting input without the prefix, the wrong passphrase, and a passphrase change keeping the data key.

## 2. Key-holder service and client

- [x] 2.1 Implement `web_app/encryption/keyholder.py`: the Unix-socket server holding the key, with status, unlock, lock, encrypt and decrypt. It starts locked, creates its runtime directory 0700, and logs start, unlock, rejection and lock through `log_event`. Add the `web_app/encryption/client.py` client, which raises `EncryptedDataLocked` and `EncryptedDataIntegrityError`. Verify with tests against an in-process key-holder on a temp socket, covering the locked-at-start, unlock/lock and wrong-passphrase scenarios.
- [x] 2.2 Add a pytest fixture that starts an in-process key-holder on a temp keyring and socket with cheap KDF parameters, plus a helper to unlock and lock it. Verify the fixture is used by the 2.1 tests.

## 3. Classification in the data layer

- [x] 3.1 Add `DataClass` and the `data_class` class attribute to `DataInterface`. Make `load_model` and `_save_model` encrypt and decrypt encrypted stores through the client, using the store-relative path. Verify with tests that an encrypted model round-trips, the file on disk has no plaintext, a plaintext file in an encrypted store is rejected, and an unencrypted model is stored unchanged.
- [x] 3.2 Mark the Todoist and Metrics data interfaces `ENCRYPTED`. Note in their READMEs that the store is encrypted. Verify with end-to-end tests that saving a goal and a metric entry writes encrypted files, and that the pages render the data while unlocked.
- [x] 3.3 Include `keyring.json` in the core `backup_data`. Verify with a test that a backup holds the keyring and the encrypted Todoist and Metrics files, and that a restored copy decrypts.
- [x] 3.4 Update `AGENTS.md` to explain that every data interface declares its classification, how encrypted stores behave while locked, and that the passphrase must be kept offline. Check that it doesn't repeat the spec.

## 4. Locked mode

- [x] 4.1 Add the `encryption` blueprint: an app-level `EncryptedDataLocked` handler rendering the locked page (503) with an admin-only unlock link, plus a `EncryptedDataIntegrityError` handler that logs and returns 500. The templates and static files live in the blueprint and follow UIUX.md and the ui-platform-support spec. Verify with tests: Todoist and Metrics pages return 503 while locked and change nothing, and Tubio, File Store, login and `/api/health` still work.
- [x] 4.2 Map `EncryptedDataLocked` in the Todoist actions API to its JSON error shape with `encrypted_data_locked` and 503. Verify with an API test while locked.
- [x] 4.3 Encrypt the Todoist idempotency cache body through the key-holder, using the Redis key as associated data. Verify with tests that the Redis value has no plaintext goal names, a replay returns the original response, and a replay while locked returns `encrypted_data_locked`.

## 5. Unlock surfaces

- [x] 5.1 Add the admin-only unlock page and the lock action, rate-limited, logging every outcome without the passphrase. Verify with tests for the correct passphrase, the wrong passphrase, a non-admin refused, and a manual lock.
- [x] 5.2 Add the `keyring` console script (`init`, `change-passphrase`, `unlock`) to `pyproject.toml`, prompting with `getpass` and refusing a second `init`. Verify with CLI tests for init, a refused re-init, a passphrase change with old and new passphrases, and unlock through the socket, and extend the console-script test.
- [x] 5.3 Make `server --debug` start the in-process key-holder on the debug socket and debug keyring. Verify by starting the debug server locally, initialising a debug keyring, and unlocking through the web page.

## 6. Migration job

- [x] 6.1 Implement and register the `encrypt-data` maintenance job. A dry run counts plaintext files in encrypted stores; applying encrypts them under each store's lock and fails while locked. Verify with tests for dry run, apply while locked, and apply twice (the second run reports nothing to do).

## 7. Deployment

- [x] 7.1 Add `nabicat-keyholder.service` (app user, `RuntimeDirectory`, `LimitCORE=0`, restart on failure) to `update_server.sh` and `setup_server.sh`, with backup and restore like the other units. Add a setup check that the host has no active swap. Verify with `test_deployment.py` tests that the unit is generated, backed up and restored.
- [x] 7.2 Restart the key-holder during deployment and rollback only when its unit or its source files changed, and log that an unlock is required when it restarts. Verify with deployment-script tests for the unchanged and changed cases.

## 8. Integration

- [ ] 8.1 Run `uv run --locked pytest tests/unit -q -m "not ffmpeg"` and `openspec validate encrypt-data-at-rest --strict`, and confirm both pass.

## Workflow follow-up

- Production rollout per design.md's Migration Plan: take a manual backup, deploy, run `keyring init`, unlock, dry-run and then apply `encrypt-data`.
- Archive the change once it has been deployed and the migration applied.
