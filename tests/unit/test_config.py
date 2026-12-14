from web_app.config import ConfigManager


def test_log_file_path_tracks_active_data_root(tmp_path):
    cfg = ConfigManager()
    previous_debug_mode = cfg.debug_mode
    previous_production_root = cfg.production_data_root
    previous_debug_root = cfg.debug_data_root

    try:
        cfg.production_data_root = tmp_path / "production-data"
        cfg.debug_data_root = tmp_path / "debug-data"

        cfg.debug_mode = False
        assert cfg.log_file_path == tmp_path / "production-data/logs/web_app.log"

        cfg.debug_mode = True
        assert cfg.log_file_path == tmp_path / "debug-data/logs/web_app.log"
    finally:
        cfg.debug_mode = previous_debug_mode
        cfg.production_data_root = previous_production_root
        cfg.debug_data_root = previous_debug_root


def test_encrypted_file_store_files_fit_one_keyholder_frame():
    """Sealed whole, a file travels base64-encoded inside one JSON frame."""
    config = ConfigManager()
    base64_bytes = config.file_store.encrypted_file_max_bytes * 4 // 3
    assert base64_bytes + 1024 * 1024 < config.encryption.max_frame_bytes
