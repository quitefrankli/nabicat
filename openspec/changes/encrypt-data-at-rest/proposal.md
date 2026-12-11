# Proposal

## Why

Todoist goals and Metrics data are personal records, but today they sit on the production disk, and in every backup, as plain JSON. Anyone who obtains a copy of the volume, a snapshot or a backup directory can read them. We want that data to be readable only by a server that the admin has unlocked with a passphrase they keep in memory. No key that could decrypt it should ever be stored on disk.

## What Changes

- **Data classification**: every data store is either *encrypted* or *unencrypted*. Todoist goals and Metrics data are encrypted. Everything else stays unencrypted and is stored as it is today: users, Tubio, Loft and File Store. Sentinel and JHunt are being sunset and stay unencrypted.
- **Encryption at rest**: encrypted data is written only in encrypted form, so tampering is detected. It is never written or cached to disk or Redis in plaintext, including in backups and in the Todoist API's idempotency replay cache.
- **Admin passphrase**: a random data key is stored only wrapped by a key derived from a passphrase the admin chooses. The admin initialises and changes the passphrase on the server. The passphrase is never stored or logged.
- **Locked and unlocked states**: the server starts locked after every boot. An admin unlocks it from an admin-only web page, or from the server's command line, and can lock it again at any time. Unlock attempts are rate-limited and audited.
- **Locked mode**: while locked, Todoist and Metrics pages show an "encrypted data is locked" page, the Todoist goals API returns a distinct locked error, and no encrypted data is read or written. Every other subapp, the health endpoint, scheduled jobs and backups keep working.
- **Migration**: a maintenance job encrypts existing plaintext Todoist and Metrics files. Encrypted stores do not read plaintext files. **BREAKING** (within nabicat): Todoist and Metrics are unavailable from the deployment of this change until an admin unlocks the server and applies the migration job.
- **Deployments**: a routine deployment keeps the server unlocked. Only a deployment that changes the key-holding service relocks it.

## Capabilities

### New Capabilities

- `data-encryption`: classifying data stores as encrypted or unencrypted, encrypting data at rest under a passphrase-unlocked key, the unlock/lock lifecycle, locked-mode behaviour, and migrating existing encrypted data.

### Modified Capabilities

- `deployment`: deployments must not relock encrypted data unless they change the key-holding service.

## Impact

- **Code**: `web_app/data_interface.py` (classification and transparent encryption in model load/save); `web_app/todoist/` and `web_app/metrics/` (declared encrypted; locked handling, including the Todoist API's error format and idempotency cache); a new `web_app/encryption/` package (cipher and keyring, the key-holder service and its client, the unlock/lock blueprint and locked page, the passphrase CLI, the migration job); `web_app/maintenance.py` (registers the migration job); `web_app/blueprint_registration.py`; `web_app/config.py` (KDF parameters, socket path, limits).
- **Server**: a new `nabicat-keyholder.service` systemd unit, installed by `update_server.sh` and `setup_server.sh`, and a one-time passphrase initialisation after the first deployment.
- **Backups**: they also contain the wrapped keyring, so a backup can be restored with the passphrase and is useless without it.
- **Development**: the debug server has its own keyring and passphrase. Production data synced to a development machine stays encrypted and needs the production passphrase.
- **Dependencies**: none new. Argon2id and AES-GCM come from the existing `cryptography` dependency.
- **Docs**: `AGENTS.md` (how stores declare their classification), and the Todoist and Metrics READMEs.
- **Out of scope**: per-user passwords, per-user keys, rotating the data key, and encrypting Tubio, Loft, File Store, users, Sentinel or JHunt data.
