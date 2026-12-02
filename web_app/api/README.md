# API

Encrypted and plain data-sync endpoints under `/api`, plus health, backup, update, maintenance, and RSA handshake operations.

- File push, pull, list, and delete endpoints share the user's File Store files and quota. File Store validates paths and owns metadata, blobs, backups, and account cleanup.
- Maintenance jobs are registered in `web_app/maintenance.py` and live in the subapp whose data they change; see `openspec/specs/maintenance-jobs/spec.md`.
