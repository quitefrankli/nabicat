## 1. Encrypt File Store metadata

- [x] 1.1 Classify File Store metadata as encrypted; verified by `test_goals_metrics_playlists_and_file_names_are_stored_encrypted_and_shown`
- [x] 1.2 Require the server to be unlocked for File Store routes, through a helper shared with Tubio; verified by `test_locked_file_store_shows_locked_page_and_json_error_and_changes_nothing`
- [x] 1.3 Remove file names and paths from File Store and sync API log events, logged error messages and File Store request events; verified by the File Store download and folder download tests asserting the names are absent from logs

## 2. Rollout

- [ ] 2.1 Deploy and run the `encrypt-data` maintenance job on production; verified by a dry run reporting 0 plaintext files
