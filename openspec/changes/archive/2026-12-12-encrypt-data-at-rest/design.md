# Design

## Context

- Every subapp persists JSON through `DataInterface.load_model` and `edit_model`, which both funnel into `load_model`/`_save_model`. Todoist (`goals.json`) and Metrics (`data.json`) store one small JSON file per user and only use these paths.
- Production runs gunicorn with several worker processes, plus separate systemd processes for scheduled jobs. A key held by one process is not visible to the others.
- Ubuntu's `redis-server` snapshots to disk, so Redis is not a safe place for keys or plaintext from encrypted stores. The Todoist API's idempotency cache currently stores full response bodies, which contain goals, in Redis.
- Backups copy files byte for byte (`_backup_subtree`, plus `users.json`), and `api-helper` syncs the data directory to development machines.
- `cryptography` 50.x is already locked and provides `AESGCM` and `Argon2id`.

## Goals / Non-Goals

**Goals:**
- One enforcement point: a store's classification alone decides encryption, so no route can forget it.
- The key never touches disk or Redis, and lives in exactly one process.
- Locking takes effect immediately for every worker.

**Non-Goals:**
- Protecting against an attacker with code execution on the running, unlocked host.
- Key rotation for the data key. Changing the passphrase re-wraps the key; it doesn't re-encrypt data.
- Streaming or large-file encryption. Encrypted stores are small JSON documents.

## Decisions

### Classification is a class attribute on the data interface
`DataInterface` gains `data_class: ClassVar[DataClass] = DataClass.UNENCRYPTED`, where `DataClass` is a `StrEnum` with `ENCRYPTED` and `UNENCRYPTED`. The Todoist and Metrics interfaces set `ENCRYPTED`. `load_model` and `_save_model` encrypt and decrypt when the store is encrypted, so `edit_model` and every `edit_*` wrapper are covered unchanged.
- *Alternative:* a path-prefix list in `ConfigManager`. Rejected: classification is owned by the subapp, and a list in config can drift from the stores it names.
- *Alternative:* per-call flags. Rejected: easy to forget.

### A key-holder service owns the key and does all crypto
A small `nabicat-keyholder` process listens on a Unix socket in a runtime directory that only the app user can access. It holds the unwrapped data key and answers `status`, `unlock(passphrase)`, `lock`, `encrypt(aad, plaintext)` and `decrypt(aad, ciphertext)`. Messages are length-prefixed JSON frames with base64 payloads.
- Workers, jobs and the CLI use a thin client and never hold the key. Lock applies instantly everywhere.
- The round trip per small file costs well under a millisecond.
- *Alternative:* hand the key to each worker to cache. Rejected: copies the key into every process, and locking would need cache invalidation.
- *Alternative:* Linux kernel keyring. Rejected: its lifetime semantics under systemd are subtle, and it needs a native binding.
- *Alternative:* Redis. Rejected: snapshots to disk.
- The systemd unit sets `LimitCORE=0` so the key can't land in a core dump. If the service crashes, systemd restarts it locked, and it logs that it started locked.

### Keyring and file format
- **Keyring:** `<data root>/keyring.json` holds `{version, kdf: {argon2id: memory, iterations, lanes, salt}, wrapped_key: nonce + AES-GCM(KEK, data_key)}`.
  - KEK = Argon2id(passphrase). Default parameters are in `ConfigManager`; tests override them with cheap values.
  - It lives outside every subapp directory and is included in core backups. It's useless without the passphrase, and a backup needs it to be restorable.
- **Encrypted-store files:** `b"NCP1" | 12-byte random nonce | AES-256-GCM ciphertext+tag`.
  - The associated data (authenticated but not encrypted) is `b"NCP1"` plus the file's *store-relative* path, for example `todoist/<folder>/goals.json`. That is the path relative to the save-data directory, which backups mirror under `backups/<timestamp>/`. Copying a file to another path or user fails authentication, while a backup copy still authenticates once it's restored to its original place.
  - On decryption, any input without the magic prefix is rejected as not encrypted.

### Locked handling is one exception mapped at the edge
The client raises `EncryptedDataLocked` when the key-holder reports locked or isn't reachable, and `EncryptedDataIntegrityError` for authentication or format failures.
- **Locked:** an app-level error handler renders the locked page with 503, plus a link to unlock for admins.
- **Todoist actions API:** its blueprint handler returns its existing error JSON shape with `encrypted_data_locked` and 503.
- **Integrity errors:** logged with `error_type` and the store path, and surfaced as 500.
- *Alternative:* checking the lock state in each route. Rejected: duplicated and easy to miss.

### Idempotency cache stores an encrypted body
The Todoist API caches its replay record with `body` encrypted by the key-holder. The associated data is the Redis key, so one cached entry can't be swapped for another. A replay that hits while locked returns the locked error.
- *Alternative:* cache only the status and re-read goals on replay. Rejected: changes replay semantics, because the replay would no longer return the original response.

### Unlock surfaces
- **Web:** an `encryption` blueprint (its own templates and static files, per AGENTS.md) provides the admin-only `GET/POST /encryption/unlock` and `POST /encryption/lock`, rate-limited with the existing limiter. Every outcome is logged through `log_event` (`encryption.unlocked`, `encryption.unlock_rejected`, `encryption.locked`).
- **CLI:** a console script, `keyring`, with `init`, `change-passphrase` and `unlock`. It prompts with hidden input, so no passphrase appears in arguments or shell history. It refuses passphrases shorter than the configured minimum. `init` and `change-passphrase` work on `keyring.json` directly with an atomic write; `unlock` talks to the socket.

### Debug server runs the key-holder in-process
`server --debug` starts the same key-holder in a background thread, on a socket under the debug data root, with the debug data root's keyring. Tests use the same in-process key-holder on a temporary socket, so they exercise the real protocol end to end.
- *Alternative:* a fake client in tests. Rejected: it wouldn't cover the protocol or locked behaviour.

### Deployment restarts the key-holder only when it changed
`update_server.sh` installs `nabicat-keyholder.service` like the other units. It restarts the service only if the unit is new or its text changed, or if `git diff --quiet <live> <candidate>` reports a difference in the key-holder's own modules (`keyholder.py`, `cipher.py`, `protocol.py`, `errors.py` under `web_app/encryption/`). Otherwise it only makes sure the service is running.
- Beyond those modules, the key-holder imports only `ConfigManager` and `log_event`. Changes to those don't restart it: the running process keeps the code it loaded.
- Rollback restores the unit file. It restarts the key-holder only if the deployment had restarted it, and disables it if the deployment had installed it.

### Migration job
`encrypt-data` lives in `web_app/encryption/maintenance.py` and is registered in `web_app/maintenance.py`.
- For each encrypted store's directory (`store_directory()`), it finds JSON files without the magic prefix and checks that each is valid JSON.
- Under `edit_model`'s lock, it re-saves the file encrypted: it reads the raw plaintext directly, bypassing the plaintext rejection.
- A dry run counts files and makes no changes. It fails if the server is locked.

## Risks / Trade-offs

- [Admin forgets the passphrase] → All encrypted data and its backups are unrecoverable. `init` warns about this and asks for the passphrase twice. AGENTS.md documents keeping an offline copy.
- [Host reboot leaves Todoist and Metrics locked until someone notices] → Admins see the locked page with an unlock link. The key-holder logs `encryption.keyholder_started_locked`, which existing log review picks up.
- [Key resident in key-holder memory could be swapped to disk] → The OCI Ubuntu image runs without swap; the server setup checks this. `LimitCORE=0` prevents core dumps.
- [Unix socket is the trust boundary] → The runtime directory is mode 0700 and owned by the app user. Any process running as that user is already trusted with the data.
- [Argon2id unlock cost] → About 1 second with a 256 MiB memory cost, paid only on unlock, inside the key-holder. Combined with rate limiting, this also limits online guessing.
- [Brief Todoist and Metrics outage at rollout] → Accepted: they work again right after unlock and migration. Everything else stays up.

## Migration Plan

1. Deploy. The key-holder unit is installed and starts locked, with no keyring yet. Todoist and Metrics show the locked page.
2. On the server, run `.venv/bin/keyring init` in the production checkout and choose the passphrase. Don't use `uv run`, which would sync the running environment. Keep an offline copy.
3. Unlock through the web page (or `keyring unlock`).
4. Run the `encrypt-data` maintenance job as a dry run, then apply it. Todoist and Metrics work again.
5. On the debug server, initialise a separate debug keyring.

**Rollback:** deploying the previous commit removes the classification. Files already encrypted would then be unreadable by the old code, so rolling back after step 4 requires restoring the pre-migration plaintext from the backup taken by the normal schedule, or from a manual backup made just before step 4. Run a manual backup before applying the migration.
