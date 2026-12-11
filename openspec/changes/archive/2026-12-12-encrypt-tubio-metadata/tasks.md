## 1. Encrypt Tubio metadata

- [x] 1.1 Classify Tubio metadata as encrypted and seal backups under the live path; verified by `tests/unit/encryption/test_encrypted_subapps.py` and the Tubio backup test
- [x] 1.2 Require the server to be unlocked for Tubio routes, with a locked page or JSON 503; verified by `test_locked_tubio_shows_locked_page_and_json_error_and_changes_nothing`
- [x] 1.3 Remove video IDs from Tubio logs and key download progress by a random client ID; verified by `tests/unit/test_tubio.py` and `tests/ui/test_tubio.py`

## 2. Locked-mode effects

- [x] 2.1 Refuse account deletion while locked; verified by `test_account_deletion_is_refused_while_locked`
- [x] 2.2 Email an alert when a backup fails; verified by `test_backup_failure_alerts_and_fails_the_systemd_job`

## 3. Rollout

- [x] 3.1 Deploy and run the `encrypt-data` maintenance job on production; verified by a dry run reporting 0 plaintext files
