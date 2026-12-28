from dataclasses import dataclass, field
from os import getenv
from pathlib import Path
from datetime import timedelta
from typing import Callable
from dotenv import load_dotenv


# Load environment variables from .env file
env_path = Path(__file__).parent.parent / '.env'
load_dotenv(env_path)


@dataclass
class RateLimitConfig:
    """Flask-Limiter limits. Each limit counts per route, per logged-in user, or
    per IP for anonymous requests. Routes without their own limit get `default`:
    generous enough for refreshes, restored tabs and quick clicks, while routes
    that are expensive or check secrets get tight limits of their own."""

    strategy: str = "moving-window"
    default: str = "120 per minute"
    login: str = "10 per minute"
    register: str = "5 per hour"
    account_delete: str = "5 per minute"
    account_password: str = "5 per minute"
    api_token: str = "5 per minute"
    api_handshake: str = "10 per minute"
    oauth_token: str = "10 per minute"
    # Failed password checks, counted across every login route. A username is
    # refused after too many failures, and so is an IP (set higher, since
    # people can share one).
    password_failures_per_user: int = 10
    password_failures_per_ip: int = 30
    password_failure_window_s: int = 15 * 60


@dataclass
class TubioConfig:
    _save_data_path: Callable[[], Path] = field(repr=False)
    search_prefix: str = ""
    max_results: int = 10
    max_search_pages: int = 3
    max_video_length: timedelta = timedelta(minutes=10)
    upload_max_bytes: int = 100 * 1024 * 1024
    direct_video_max_length: timedelta = timedelta(hours=1)
    admin_direct_video_max_length: timedelta = timedelta(hours=10)
    # Ordered fallback tiers for the YouTube results `sp` duration filter:
    # no filter -> short (<4 min) -> medium (4-20 min). Each fetch is appended
    # until the requested page is filled, so long-stream-heavy queries still
    # surface short videos buried below them.
    search_length_filter_sps: tuple = (None, "EgIYAQ==", "EgIYAw==")
    test_video_id: str = "3G4cwFIh_Ns"
    upload_allowed_extensions: tuple = ("mp3", "mp4", "m4a")
    upload_transcode_format: str = "mp4"
    upload_transcode_bitrate: str = "128k"
    # Uploads that need converting are refused beyond this length. The timeout
    # stays below the request timeouts of gunicorn and nginx.
    upload_max_duration: timedelta = timedelta(hours=4)
    upload_transcode_timeout_s: float = 240.0
    upload_probe_timeout_s: float = 10.0
    download_progress_poll_interval_s: float = 0.3
    # Each progress stream holds a server thread, so it ends after this long
    # and the browser's EventSource reconnects.
    download_progress_stream_max_s: float = 15.0
    download_progress_rate_limit: str = "20 per minute"
    # TTL for the Redis download-progress record. Outlives a normal download so
    # the SSE client (possibly on another gunicorn worker) can read it; expires
    # on its own if a download dies without clearing the key.
    download_progress_ttl_s: int = 3600
    download_progress_redis_prefix: str = "nabicat:tubio:progress:"
    # Progress is keyed by a random ID the client generates per download, so
    # neither the progress URL nor the Redis key reveals the video.
    download_progress_id_pattern: str = r"[0-9a-f]{32}"
    youtube_403_fallback_player_client: str = "web"
    youtube_watch_url_template: str = "https://www.youtube.com/watch?v={video_id}"
    youtube_mix_url_template: str = "https://www.youtube.com/watch?v={video_id}&list=RD{video_id}"
    youtube_thumbnail_url_template: str = "https://i.ytimg.com/vi/{video_id}/mqdefault.jpg"
    youtube_search_url: str = "https://www.youtube.com/results"
    youtube_url_patterns: tuple[str, ...] = (
        r'(?:https?://)?(?:www\.)?youtube\.com/watch\?v=([a-zA-Z0-9_-]{11})',
        r'(?:https?://)?(?:www\.)?youtube\.com/shorts/([a-zA-Z0-9_-]{11})',
        r'(?:https?://)?youtu\.be/([a-zA-Z0-9_-]{11})',
        r'(?:https?://)?(?:www\.)?youtube\.com/embed/([a-zA-Z0-9_-]{11})',
    )
    youtube_search_request_timeout_s: float = 10.0
    youtube_thumbnail_request_timeout_s: float = 10.0
    cookie_keepalive_url: str = "https://www.youtube.com/feed/subscriptions"
    cookie_keepalive_timeout_s: float = 30.0
    cookie_keepalive_user_agent: str = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
    youtube_download_format: str = "bestaudio[ext=m4a]/bestaudio/best"
    youtube_audio_preferred_codec: str = "m4a"
    youtube_audio_preferred_quality: str = "32"
    default_playlist_name: str = "Favourites"
    trackbar_volume_min_percent: int = 0
    trackbar_volume_max_percent: int = 100
    trackbar_volume_step_percent: int = 1
    trackbar_default_volume_percent: int = 80
    trackbar_volume_storage_key: str = "tubio.volume"
    trackbar_muted_storage_key: str = "tubio.muted"
    sidebar_collapsed_storage_key: str = "tubioSidebarCollapsed"
    sidebar_selected_storage_key: str = "tubioSelectedPlaylist"
    autocomplete_max_suggestions: int = 8
    autocomplete_min_query_len: int = 2
    autocomplete_debounce_ms: int = 200
    autocomplete_suggest_url: str = "https://suggestqueries.google.com/complete/search"
    autocomplete_request_timeout_s: float = 3.0
    surprise_mix_entries_per_seed: int = 15
    # Mixes fetched per request before giving up; each one is a YouTube request.
    surprise_max_seeds: int = 5
    # Number of Surprise metadata entries kept ready ahead of playback.
    surprise_buffer_size: int = 5
    surprise_grow_batch_size: int = 1
    surprise_playlist_name: str = "Surprise Playlist"
    surprise_playlist_storage_key: str = "__surprise_playlist__"
    crc_collision_attempts: int = 100
    search_playlist_name: str = "Played from search"
    search_playlist_storage_key: str = "__search_playlist__"
    search_playlist_max_tracks: int = 20
    youtube_video_id_pattern: str = r"[A-Za-z0-9_-]{11}"
    # Shared by every temporary playlist (Discover and Played from search).
    temporary_playlist_inactivity_ttl_s: int = 3600
    temporary_media_rate_limit: str = "30 per minute"
    playlist_create_rate_limit: str = "10 per minute"
    playlist_move_rate_limit: str = "20 per minute"
    playlist_delete_rate_limit: str = "10 per minute"
    upload_rate_limit: str = "20 per minute"
    audio_serve_rate_limit: str = "100 per second"
    resync_rate_limit: str = "5 per minute"
    client_log_rate_limit: str = "30 per minute"
    # Each of these reaches YouTube or Google from the server.
    search_rate_limit: str = "30 per minute"
    suggest_rate_limit: str = "60 per minute"
    download_rate_limit: str = "10 per minute"
    client_log_max_length: int = 2000
    client_log_scopes: tuple[str, ...] = (
        "discover-initialize",
        "media-element",
        "media-session-metadata",
        "offline-clear",
        "offline-forget",
        "offline-refresh",
        "offline-save",
        "playback-request",
        "surprise-payload",
        "surprise-refresh",
        "track-prefetch",
    )
    surprise_cache_claim_ttl_s: int = 3600
    surprise_cache_claim_token_bytes: int = 12
    # Polling must stay within temporary_media_rate_limit.
    surprise_cache_poll_interval_ms: int = 3000
    # How long an audio request waits for another request's download of the track.
    audio_cache_wait_s: float = 30.0
    audio_cache_wait_poll_s: float = 0.5
    surprise_cache_redis_prefix: str = "nabicat:tubio:cache:"

    @property
    def cookie_path(self) -> Path:
        return self._save_data_path() / "cookies.txt"

    def direct_video_limit(self, is_admin: bool) -> timedelta:
        return self.admin_direct_video_max_length if is_admin else self.direct_video_max_length


@dataclass
class EncryptionConfig:
    """Encryption at rest for encrypted data stores (see the data-encryption spec)."""

    _save_data_path: Callable[[], Path] = field(repr=False)
    _debug_mode: Callable[[], bool] = field(repr=False)
    production_socket_path: Path = Path("/run/nabicat-keyholder/keyholder.sock")
    # Relative to the debug data root's parent, beside (not inside) the data directory.
    debug_socket_relative_path: str = "run/keyholder.sock"
    # Not a secret: lets the debug server unlock its own data without asking.
    debug_passphrase: str = "nabicat debug data"
    socket_dir_mode: int = 0o700
    socket_file_mode: int = 0o600
    keyring_filename: str = "keyring.json"
    keyring_version: int = 1
    key_bytes: int = 32
    nonce_bytes: int = 12
    argon2_salt_bytes: int = 16
    argon2_memory_kib: int = 256 * 1024
    argon2_iterations: int = 3
    argon2_lanes: int = 4
    min_passphrase_length: int = 12
    # Unlock runs Argon2id in the key-holder, so allow well over its cost.
    client_timeout_s: float = 30.0
    max_frame_bytes: int = 64 * 1024 * 1024
    # Request uploads up to this size stay in memory; larger ones spill to an encrypted temp file.
    spool_memory_max_bytes: int = 500 * 1024
    unlock_rate_limit: str = "5 per minute"

    @property
    def socket_path(self) -> Path:
        if self._debug_mode():
            return self._save_data_path().parent / self.debug_socket_relative_path
        return self.production_socket_path

    @property
    def keyring_path(self) -> Path:
        return self._save_data_path() / self.keyring_filename


@dataclass
class TodoistConfig:
    default_page_size: int = 8
    goal_drag_hold_ms: int = 350
    goal_drag_move_threshold_px: int = 8
    goal_drag_hover_expand_ms: int = 650
    velocity_average_weeks: int = 4
    image_formats: tuple[str, ...] = ("PNG", "JPEG", "WEBP")
    images_per_request: int = 10
    image_max_px: int = 2560
    image_quality: int = 90
    image_max_pixels: int = 50_000_000
    user_images_max_bytes: int = 200 * 1024 * 1024
    image_rate_limit: str = "20 per second"
    image_load_stagger_ms: int = 100
    image_load_max_retries: int = 3
    image_load_retry_delay_ms: int = 1_000


@dataclass
class GPTActionsConfig:
    authorization_code_ttl_s: int = 600
    access_token_ttl_s: int = 3600
    refresh_token_ttl_s: int = 30 * 24 * 60 * 60
    consent_ttl_s: int = 365 * 24 * 60 * 60
    read_scope: str = "todoist.goals.read"
    default_page_size: int = 50
    max_page_size: int = 100
    idempotency_ttl_s: int = 24 * 60 * 60
    idempotency_pending_ttl_s: int = 60
    idempotency_key_max_length: int = 200

    @property
    def client_id(self) -> str:
        return getenv("OAUTH_CLIENT_ID", "")

    @property
    def client_secret(self) -> str:
        return getenv("OAUTH_CLIENT_SECRET", "")

    @property
    def client_secret_hash(self) -> str:
        return getenv("OAUTH_CLIENT_SECRET_HASH", "")

    @property
    def redirect_uris(self) -> tuple[str, ...]:
        return tuple(
            uri.strip()
            for uri in getenv("OAUTH_REDIRECT_URIS", "").split(",")
            if uri.strip()
        )


@dataclass
class LogConfig:
    relative_path: Path = Path("logs/web_app.log")
    rotation_max_bytes: int = 5_000_000
    rotation_backup_count: int = 20


@dataclass
class ClientMapConfig:
    default_output: str = "client_map.html"
    output_file_mode: int = 0o600
    # A client is called a prober when at least this share of its requests, and
    # this many of them, are for URLs the site does not have.
    prober_unknown_share: float = 0.5
    prober_min_unknown: int = 3
    # The free plan has no HTTPS endpoint.
    geo_url: str = "http://ip-api.com/batch"
    geo_batch_size: int = 100
    # It allows 15 batches a minute.
    geo_max_ips: int = 1500
    geo_timeout_s: int = 8


@dataclass
class LoftConfig:
    quitefrankli_slug: str = "quitefrankli"
    # A gallery page loads many assets at once.
    asset_rate_limit: str = "20 per second"
    gallery_upload_endpoints: frozenset[str] = frozenset(
        {"loft.new_post", "loft.edit_post", "loft.add_gallery_images"}
    )
    non_admin_quota_bytes: int = 50 * 1024 * 1024
    admin_quota_bytes: int = 10 * 1024 * 1024 * 1024
    gallery_max_files_per_upload: int = 20
    gallery_max_videos_per_upload: int = 5
    gallery_media_filename_max_chars: int = 100
    gallery_upload_stream_chunk_bytes: int = 1024 * 1024
    gallery_upload_max_total_bytes: int = 2 * 1024 * 1024 * 1024
    gallery_request_max_bytes: int = 2 * 1024 * 1024 * 1024 + 2 * 1024 * 1024
    gallery_quota_lock_timeout_s: int = 30
    gallery_quota_lock_blocking_timeout_s: float = 10.0
    gallery_staging_root: Path | None = None
    gallery_staging_dirname: str = "loft-gallery-upload-staging"
    gallery_staging_dir_mode: int = 0o700
    gallery_staging_max_age_s: int = 3600
    gallery_publish_journal_prefix: str = ".gallery-publish-"
    gallery_publish_journal_suffix: str = ".json"
    gallery_backup_excluded_names: tuple[str, ...] = (
        ".gallery-upload-staging",
        ".raw-post-staging",
    )
    gallery_image_max_upload_bytes: int = 100 * 1024 * 1024
    gallery_image_allowed_formats: tuple[str, ...] = (
        "AVIF",
        "BMP",
        "GIF",
        "HEIF",
        "JPEG",
        "MPO",
        "PNG",
        "TIFF",
        "WEBP",
    )
    gallery_display_max_px: int = 1400
    gallery_display_quality: int = 80
    # Small WebP stored beside each item (image downscale or video poster
    # frame) for landing covers, gallery tiles and edit tiles.
    gallery_thumb_max_px: int = 640
    gallery_thumb_quality: int = 75
    gallery_thumb_dirname: str = "thumbs"
    gallery_video_poster_time_s: float = 1.0
    # Uploads are unpacked and checked here, beside the projects directory so that
    # moving a finished post into place is atomic.
    raw_post_staging_dirname: str = ".raw-post-staging"
    # Raw posts may ship an optional cover image at the root of their folder.
    raw_post_cover_filenames: tuple[str, ...] = ("cover.webp", "cover.png", "cover.jpg", "cover.jpeg")
    gallery_video_poster_timeout_s: int = 30
    max_image_pixels: int = 120_000_000
    gallery_image_max_batch_pixels: int = 1_200_000_000
    gallery_video_max_upload_bytes: int = 1024 * 1024 * 1024
    gallery_video_max_duration_s: int = 300
    gallery_video_allowed_demuxers: tuple[str, ...] = (
        "avi",
        "matroska",
        "mov",
        "webm",
    )
    gallery_video_protocol_whitelist: str = "file"
    gallery_video_probe_size_bytes: int = 10 * 1024 * 1024
    gallery_video_analyze_duration_us: int = 10 * 1_000_000
    gallery_video_probe_timeout_s: int = 20
    gallery_video_max_input_width_px: int = 8192
    gallery_video_max_input_height_px: int = 8192
    gallery_video_max_input_pixels: int = 40_000_000
    gallery_video_max_input_fps: int = 240
    gallery_video_max_width_px: int = 1280
    gallery_video_max_height_px: int = 720
    gallery_video_max_output_fps: int = 60
    gallery_video_max_output_bytes: int = 100 * 1024 * 1024
    gallery_video_duration_tolerance_s: float = 0.5
    gallery_video_ffmpeg_threads: int = 2
    gallery_video_ffmpeg_max_alloc_bytes: int = 512 * 1024 * 1024
    gallery_video_max_muxing_queue_packets: int = 1024
    gallery_video_h264_preset: str = "veryfast"
    gallery_video_h264_crf: int = 28
    gallery_video_h264_profile: str = "high"
    gallery_video_h264_level: str = "3.2"
    gallery_video_output_encoder: str = "libx264"
    gallery_video_output_codec: str = "h264"
    gallery_video_output_codec_tag: str = "avc1"
    gallery_video_output_pixel_format: str = "yuv420p"
    gallery_video_output_audio_codec: str = "aac"
    gallery_video_output_audio_encoder: str = "aac"
    gallery_video_output_audio_codec_tag: str = "mp4a"
    gallery_video_output_audio_profile: str = "aac_low"
    gallery_video_output_color_space: str = "bt709"
    gallery_video_output_color_range: str = "tv"
    gallery_video_sd_input_color_space: str = "smpte170m"
    gallery_video_hd_input_color_space: str = "bt709"
    gallery_video_sd_max_height_px: int = 576
    gallery_video_output_format: str = "mp4"
    gallery_video_output_demuxer: str = "mov"
    gallery_video_audio_bitrate: str = "96k"
    gallery_video_audio_channels: int = 2
    gallery_video_audio_sample_rate_hz: int = 48_000
    gallery_video_hdr_peak_nits: int = 100
    gallery_video_hdr_desaturation: float = 0.5
    gallery_video_hdr_tonemap_algorithm: str = "mobius"
    gallery_video_hdr_transfers: tuple[str, ...] = (
        "arib-std-b67",
        "smpte2084",
    )
    gallery_video_private_metadata_fragments: tuple[str, ...] = (
        "artist",
        "comment",
        "copyright",
        "creation_time",
        "description",
        "device",
        "gps",
        "location",
        "make",
        "model",
        "title",
    )
    gallery_video_transcode_timeout_s: int = 180
    # Lazy thumbnails load a few at a time, each loader pausing between images;
    # concurrency * 1000 / stagger_ms stays within asset_rate_limit.
    gallery_image_concurrency: int = 4
    gallery_image_stagger_ms: int = 200
    gallery_image_max_retries: int = 3
    gallery_image_retry_delay_ms: int = 1000
    # Front-page collage: random public gallery images, fewer on phones.
    home_collage_count: int = 9
    home_collage_phone_count: int = 5
    # Random per-piece jitter on scrapbook pages, applied in the browser.
    scrapbook_max_tilt_deg: float = 3.0
    scrapbook_max_offset_px: int = 12
    title_max_chars: int = 120
    description_max_chars: int = 2048
    project_slug_max_chars: int = 64


@dataclass
class FileStoreConfig:
    # Files up to this size are encrypted at rest as one sealed unit; it must
    # fit a key-holder frame (EncryptionConfig.max_frame_bytes) after base64.
    encrypted_file_max_bytes: int = 16 * 1024 * 1024
    # nginx streams this endpoint's body instead of storing it first.
    streamed_upload_endpoint: str = "file_store.upload_file"
    text_preview_max_bytes: int = 512 * 1024
    preview_extensions: dict[str, tuple[str, ...]] = field(default_factory=lambda: {
        'pdf': ('.pdf',),
        'text': (
            '.txt', '.log', '.csv', '.tsv', '.json', '.yaml', '.yml',
            '.toml', '.ini', '.xml', '.py', '.js', '.ts', '.css', '.sh', '.sql',
        ),
        'markdown': ('.md', '.markdown'),
        'image': ('.jpg', '.jpeg', '.png', '.gif', '.webp', '.avif'),
        'audio': ('.mp3', '.wav', '.m4a', '.ogg', '.flac'),
        'video': ('.mp4', '.webm', '.mov'),
    })
    non_admin_quota_bytes: int = 30 * 1024 * 1024
    admin_quota_bytes: int = 10 * 1024 * 1024 * 1024
    upload_stream_chunk_bytes: int = 1024 * 1024
    # The image grid requests many thumbnails at once; admins are exempt from the upload limit.
    thumbnail_rate_limit: str = "30 per second"
    upload_rate_limit: str = "10 per second"
    # Size of the random ID each stored blob gets; fits a signed 64-bit integer.
    blob_id_bits: int = 63
    folder_upload_max_entries: int = 10_000
    # Every user's names share one metadata file, so new paths and the number of
    # files and folders per user are bounded.
    path_max_chars: int = 1024
    path_max_depth: int = 32
    mime_type_max_chars: int = 127
    user_max_entries: int = 20_000
    # General-purpose bit 0 of a zip entry (APPNOTE 4.4.4).
    zip_encrypted_flag: int = 0x1
    archive_stream_chunk_bytes: int = 256 * 1024
    thumbnail_max_px: int = 300
    thumbnail_jpeg_quality: int = 85
    # Decoded size limit, applied after JPEGs are reduced while decoding.
    thumbnail_max_image_pixels: int = 64_000_000
    thumbnail_formats: tuple[str, ...] = (
        "AVIF", "BMP", "GIF", "HEIF", "ICO", "JPEG", "MPO", "PNG", "TIFF", "WEBP",
    )
    thumbnail_load_stagger_ms: int = 200
    thumbnail_load_max_retries: int = 3
    thumbnail_retry_delay_ms: int = 1_000
    gallery_columns_min: int = 2
    gallery_columns_max: int = 10
    gallery_columns_default: int = 5
    gallery_min_tile_px: int = 40
    gallery_density_storage_key: str = "file_store.gallery_columns"
    preview_mobile_max_width_px: int = 768
    preview_gesture_lock_px: int = 8
    preview_gesture_commit_ratio: float = 0.2
    preview_gesture_animation_ms: int = 240
    preview_gesture_edge_resistance: float = 0.25
    preview_gesture_shrink_ratio: float = 0.2
    preview_double_tap_ms: int = 300
    preview_double_tap_distance_px: int = 40
    preview_double_tap_zoom: float = 2.5
    image_cache_version: int = 1
    image_cache_max_entry_bytes: int = 32 * 1024 * 1024
    image_cache_max_entries: int = 128


@dataclass
class ProxyConfig:
    request_timeout_s: int = 10
    max_redirects: int = 5
    response_max_bytes: int = 5 * 1024 * 1024
    response_read_chunk_bytes: int = 64 * 1024
    redirect_status_codes: tuple[int, ...] = (301, 302, 303, 307, 308)
    allowed_content_types: tuple[str, ...] = (
        "text/html",
        "text/plain",
        "image/avif",
        "image/gif",
        "image/jpeg",
        "image/png",
        "image/webp",
    )
    blocked_metadata_hostnames: tuple[str, ...] = (
        "metadata",
        "metadata.aws.internal",
        "metadata.azure.internal",
        "metadata.google.internal",
    )
    user_agent: str = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    )


@dataclass(frozen=True)
class LauncherApp:
    """An app listed on the launcher and in the navbar's Apps menu."""
    name: str
    path: str
    icon: str
    style: str
    # Static file shown on the launcher instead of the icon: (endpoint, filename).
    image: tuple[str, str] | None = None


@dataclass(frozen=True)
class HomeScreenApp:
    """An app users can add to their phone's home screen."""
    name: str
    icon: str
    # Without one, the icon opens the page it was added from.
    start_url: str | None = None


class ConfigManager:
    _instance = None  # Class-level variable to store the single instance

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            # If no instance exists, create a new one
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        # __init__ will be called every time, even for existing instances,
        # but the configuration loading logic should only run once.
        if hasattr(self, '_initialized'):
            return

        self._initialized = True
        self.deno_version = "v2.3.3"
        self.chart_default_months = 3
        self.chart_max_count_ticks = 5
        self.chart_range_months = {"1M": 1, "3M": 3, "1Y": 12}
        # Honeydew-derived series colors, ordered so neighbours stay distinct when colorblind.
        self.chart_colors = ["#5E8A4A", "#8E5BA6", "#D9643F", "#3F7FBF", "#B8860B"]
        self.chart_grid_color = "#E7EEE3"
        self.chart_text_color = "#5A6B5A"
        self.metrics_sparkline_points = 30
        self.metrics_sparkline_width = 100
        self.metrics_sparkline_height = 30
        self.metrics_subplot_name_max_length = 50
        self.metrics_note_max_length = 500
        self.debug_mode = False
        self.production_data_root = Path.home() / ".nabicat" / "data"
        self.youtube_direct_timeout_s = 15
        self.youtube_direct_max_page_bytes = 5 * 1024 * 1024
        self.youtube_direct_max_media_bytes = 20 * 1024 * 1024
        self.youtube_direct_chunk_bytes = 64 * 1024
        self.debug_data_root = Path.home() / ".nabicat_debug" / "data"
        self.server_host = "0.0.0.0"
        self.server_default_port = 8472
        self.session_lifetime = timedelta(days=5)
        # CSRF tokens stay valid for the whole session; a time limit broke
        # long-lived pages (e.g. Tubio playback) without meaningful security gain.
        self.csrf_time_limit_s = None
        self.session_cookie_name = "session"
        self.debug_session_cookie_name = "session_debug"
        self.site_url = getenv("SITE_URL") or "https://nabicat.site"
        # External apps (separate packages, see AGENTS.md): URL prefix ->
        # "module:attribute" of the app's Flask Blueprint. Apps that are not
        # installed are skipped.
        self.external_apps = {"/infer": "infer.web:blueprint"}
        self.launcher_apps = {
            "Public": (
                LauncherApp("QRead", "/qread", "bi-qr-code-scan", "app-icon-simulations"),
                LauncherApp("Loft", "/", "bi-images", "app-icon-loft", ("loft.static", "loft-icon.webp")),
                LauncherApp("Simulations", "/simulations", "bi-grid-3x3-gap-fill", "app-icon-simulations"),
            ),
            "Private": (
                LauncherApp("Metrics", "/metrics", "bi-graph-up-arrow", "app-icon-metrics"),
                LauncherApp("Tubio", "/tubio", "bi-music-note-beamed", "app-icon-tubio"),
                LauncherApp("Todoist", "/todoist", "bi-check2-square", "app-icon-todoist"),
                LauncherApp("File Store", "/file_store", "bi-cloud-upload-fill", "app-icon-file-store"),
            ),
        }
        # Listed for admins only, after the others.
        self.launcher_admin_apps = {
            "Admin": (
                LauncherApp("Proxy", "/proxy", "bi-globe2", "app-icon-proxy"),
            ),
        }
        # Keyed by request app (see web_routes._request_app); "web" covers the
        # pages outside any subapp. Icons are shared static files because some
        # subapps serve theirs only after login.
        self.default_home_screen_app = "web"
        self.home_screen_apps = {
            "web": HomeScreenApp("NabiCat", "home-screen/nabicat.png"),
            "file_store": HomeScreenApp("File Store", "home-screen/file-store.png", "/file_store/"),
            "metrics": HomeScreenApp("Metrics", "home-screen/metrics.png", "/metrics/"),
            "todoist": HomeScreenApp("Todoist", "home-screen/todoist.png", "/todoist/"),
            "tubio": HomeScreenApp("Tubio", "home-screen/tubio.png", "/tubio/"),
        }
        self.home_screen_icon_size = "512x512"
        self.theme_color = "#87A878"
        self.home_screen_background_color = "#F3F8EE"
        # Remote MCP endpoint for AI assistant custom connectors (Claude, ChatGPT).
        self.mcp_url_prefix = "/mcp"
        self.mcp_server_name = "nabicat"
        self.mcp_server_version = "1.0.0"
        # Newest first; the first entry is offered when a client asks for an unknown version.
        self.mcp_protocol_versions = ("2025-11-25", "2025-06-18", "2025-03-26")
        self.mcp_ping_timezone = "Australia/Sydney"
        self.redis_url = getenv("REDIS_URL") or "redis://127.0.0.1:6379/0"
        self.redis_readiness_timeout_s = 5.0
        self.redis_readiness_poll_s = 0.1
        self.test_server_startup_timeout_s = 30.0
        self.test_server_poll_interval_s = 0.1
        self.test_server_stop_timeout_s = 5.0
        self.test_server_request_timeout_s = 1.0
        self.password_hash_method = "scrypt"
        self.password_hash_prefix = "nabicat$"
        self.api_jwt_lifetime_s = 24 * 60 * 60
        self.api_jwt_algorithm = "HS256"
        self.api_jwt_issuer = "nabicat"
        self.api_jwt_audience = "nabicat-api"
        self.api_jwt_key_context = b"nabicat-api-jwt"
        self.api_helper_config_path = Path.home() / ".config" / "nabicat" / "api-helper.json"
        self.api_helper_config_file_mode = 0o600
        self.api_helper_config_dir_mode = 0o700
        self.api_helper_default_base_url = "https://nabicat.site"
        self.api_helper_login_timeout_s = 10.0
        self.api_helper_payload_confirm_bytes = 1000
        self.api_logs_default_tail = 100
        # Large enough that downloading every retained request stays within the
        # default rate limit.
        self.api_logs_page_size = 2000
        self.api_logs_read_chunk_bytes = 64 * 1024
        self.api_logs_cursor_max_age_s = 3600
        self.api_logs_cursor_salt = "api.logs.cursor"
        self.api_helper_upload_confirm_bytes = 100 * 1024 * 1024
        self.api_transfer_chunk_bytes = 64 * 1024
        self.api_transfer_gzip_window_bits = 31
        self.api_transfer_compressed_extensions = frozenset({
            ".jpg", ".jpeg", ".png", ".webp", ".avif", ".heic", ".heif", ".jxl",
            ".mp4", ".m4v", ".webm", ".mkv", ".mov", ".mpeg", ".mpg",
            ".mp3", ".aac", ".m4a", ".ogg", ".opus", ".flac",
            ".zip", ".7z", ".rar", ".gz", ".bz2", ".xz", ".zst", ".lz4", ".br",
            ".tgz", ".tbz2", ".txz",
            ".docx", ".xlsx", ".pptx", ".docm", ".xlsm", ".pptm",
            ".odt", ".ods", ".odp", ".woff2",
        })
        self.api_helper_default_browser = "chrome"
        self.api_helper_default_browser_profile = "Profile 1"
        self.api_helper_cookie_domains = ("youtube.com", "google.com", "googlevideo.com")
        self.api_helper_patch_archive = "_commit_patches.zip"
        # Production runs as an unprivileged app user; the deploy account
        # syncs its data through sudo.
        self.app_user = "nabi"
        self.api_helper_sync_source = f"nabicat.site:/home/{self.app_user}/.nabicat"
        self.api_helper_sync_rsync_path = f"sudo -u {self.app_user} rsync"
        self.api_helper_sync_excludes = ("backups/", "data/logs/")
        self.api_helper_timeout_s = 130.0
        self.gunicorn_workers = 4
        self.gunicorn_worker_class = "gthread"
        self.gunicorn_threads = 8
        self.gunicorn_request_timeout_s = 300
        self.gunicorn_graceful_timeout_s = 300
        self.deployment_canary_port = 5001
        self.deployment_health_attempts = 30
        self.deployment_health_interval_s = 1
        self.deployment_verification_timeout_s = 900
        self.deployment_verification_interval_s = 5
        self.deployment_verification_request_timeout_s = 10
        self.deployment_trigger_timeout_s = 30
        self.deployment_git_timeout_s = 60
        self.ci_slow_test_count = 20
        self.integration_request_timeout_s = 15
        # Shared by the deploy user and the app user (via the app user's group):
        # the deployment/scheduled-job lock and patches queued for deployment.
        self.deployment_spool_dir = Path("/var/lib/nabicat-deploy")
        self.deployment_lock_path = self.deployment_spool_dir / "update.lock"
        self.deployment_patch_file_mode = 0o640
        self.deployment_unit_name = "nabicat-deploy@.service"
        self.deployment_patch_unit_name = "nabicat-deploy-patch@.service"
        # Patch deployments run code that came in through the web app, not
        # from the reviewed main branch, as the deploy account (which has
        # sudo). Anyone who compromised the app could use them to get root,
        # so they stay off; setup_server.sh only lets the app user start the
        # patch unit while this is on.
        self.deployment_patches_enabled = False
        self.deployment_patches_disabled_message = (
            "Patch deployments are disabled: they would let the web app deploy unreviewed "
            "code as the deploy account. Push the commits to main and let CI deploy them."
        )
        self.deployment_start_timeout_s = 30
        self.scheduled_job_service_unit_name = "nabicat-scheduled-job@.service"
        self.scheduled_job_timeout_s = 3600
        self.scheduled_backup_job_id = "backup"
        self.scheduled_cookie_keepalive_job_id = "cookie-keepalive"
        self.scheduled_download_health_check_job_id = "download-health-check"
        self.scheduled_job_timers = (
            (
                "nabicat-backup.timer",
                self.scheduled_backup_job_id,
                "Sun *-*-* 00:00:00",
            ),
            (
                "nabicat-cookie-keepalive.timer",
                self.scheduled_cookie_keepalive_job_id,
                "*-*-* 04:00:00",
            ),
            (
                "nabicat-download-health-check.timer",
                self.scheduled_download_health_check_job_id,
                "*-*-* 04:10:00",
            ),
        )
        self.log_format = (
            "%(asctime)s %(levelname)s worker=%(process)d "
            "thread=%(thread)d %(message)s"
        )
        self.request_id_header = "X-Request-ID"
        # Sent on every response that does not set its own value. The CSP only
        # blocks framing and plugins: a script-src policy would break the inline
        # Plotly charts.
        self.security_headers = {
            "Strict-Transport-Security": "max-age=31536000",
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Referrer-Policy": "strict-origin-when-cross-origin",
            "Content-Security-Policy": "frame-ancestors 'none'; object-src 'none'; base-uri 'self'",
        }
        self.request_log_warning_status = 400
        self.request_log_error_status = 500
        # Apps whose URLs embed encrypted data (file names); their request
        # events log only the route template, never the path.
        self.request_log_path_redacted_apps = frozenset({"file_store"})
        # rmw_lock lease TTL, acquisition deadline, and renewal cadence. Active
        # holders renew; crashed holders expire after the TTL.
        self.rmw_lock_timeout_s = 10
        self.rmw_lock_blocking_timeout_s = 5.0
        self.rmw_lock_renewal_interval_s = 3.0
        # Unreferenced data files younger than this may belong to an upload,
        # download or transcode in progress, so orphan removal keeps them.
        self.orphan_min_age_s = 24 * 60 * 60
        self.app_data_file_mode = 0o600
        self.app_data_dir_mode = 0o700
        self.private_data_umask = 0o077
        self.app_user_folder_pattern = r"[a-z0-9][a-z0-9._-]*"
        self.atomic_write_file_mode = 0o600
        self.atomic_write_chunk_size = 1024 * 1024
        self.random_string_length = 10
        self.random_generation_attempts = 100
        self.backup_max_count = 8
        self.qread_max_image_bytes = 20 * 1024 * 1024
        self.qread_scan_max_dimension = 1600
        self.qread_scan_interval_ms = 200
        self.qread_qr_quiet_modules = 4
        self.qread_qr_module_pixels = 8
        # Animated QR file stream: fixed version 15 / level L holds 520 bytes,
        # minus the 17-byte frame header.
        self.qread_stream_qr_version = 15
        self.qread_stream_qr_level = "L"
        self.qread_stream_chunk_bytes = 500
        self.qread_stream_frame_ms = 120
        self.qread_stream_scan_interval_ms = 15
        self.qread_stream_scan_max_dimension = 960
        self.qread_stream_max_file_bytes = 256 * 1024
        self.qread_stream_soliton_c = 0.1
        self.qread_stream_soliton_delta = 0.5
        # Unmatched paths containing these segments are high-confidence
        # vulnerability probes. They receive a direct 404 without generic
        # request lifecycle logs; ordinary unknown URLs remain logged.
        self.scanner_path_segment_names = frozenset({
            ".aws",
            ".env",
            ".git",
            ".mist",
            ".ssh",
            "actuator",
            "dns-query",
            "eval-stdin.php",
            "phpunit",
            "xmlrpc",
            "xmlrpc.php",
        })
        self.scanner_path_segment_prefixes = (
            ".env.",
            "phpmyadmin",
            "wp-",
        )
        self.scanner_methods = frozenset({"PROPFIND", "TRACK", "TRACE"})
        self.rate_limited_retry_after_s = 2
        self.cache_max_age = 606461 # Default cache max age (1 week) in seconds, can be overridden by environment variable
        self.cache_browser_max_size_bytes = 10 * 1024 * 1024 * 1024
        self.cache_service_worker_version = "v3"
        self.cache_service_worker_prefix = "nabicat-cache-"
        self.cache_versioned_static_path_prefixes = (
            "/static/",
            "/file_store/static/",
            "/loft/static/",
            "/metrics/static/",
            "/proxy/static/",
            "/qread/static/",
            "/simulations/static/",
            "/todoist/static/",
            "/tubio/static/",
        )
        self.cache_public_media_path_prefixes = (
            "/tubio/thumbnail/",
        )
        # Audio is cached only when the page asks the worker to save it, so
        # the storage budget is enforced; ranged playback is served from it.
        self.cache_offline_audio_path_prefixes = (
            "/tubio/audio/",
        )
        self.cache_service_worker_ready_timeout_ms = 5000
        self.cache_service_worker_message_timeout_ms = 5000
        self.cache_service_worker_save_timeout_ms = 120000
        self.cache_public_media_endpoints = frozenset({
            "tubio.serve_audio",
            "tubio.serve_thumbnail",
        })
        self.git_command_timeout_s = 2
        self.ytdlp_pypi_url = "https://pypi.org/pypi/yt-dlp/json"
        self.ytdlp_update_timeout_s = 10.0
        self.access_denied_redirect_endpoint = "apps"
        self.admin_access_denied_message = "You need admin access to use this app."
        self.smtp_port = 587
        self.project_dir = Path.cwd()
        # TTL for the ephemeral RSA keypair minted during the encrypted-request
        # handshake. Surfaced to clients as `expires_in` in /api/handshake.
        self.ephemeral_key_ttl_s = 300
        # Largest decompressed body accepted in an encrypted request; bounds
        # gzip bombs sent before the caller is authenticated.
        self.encrypted_request_max_bytes = 1024 * 1024
        # Largest request body accepted by routes that take no uploads; upload
        # routes get their own caps (see NabicatRequest in app.py).
        self.request_max_bytes = 10 * 1024 * 1024
        self.tubio = TubioConfig(lambda: self.save_data_path)
        self.todoist = TodoistConfig()
        self.rate_limits = RateLimitConfig()
        self.encryption = EncryptionConfig(lambda: self.save_data_path, lambda: self.debug_mode)
        self.gpt_actions = GPTActionsConfig()
        self.log = LogConfig()
        self.client_map = ClientMapConfig()
        self.loft = LoftConfig()
        self.file_store = FileStoreConfig()
        self.proxy = ProxyConfig()

    @property
    def save_data_path(self) -> Path:
        return self.debug_data_root if self.debug_mode else self.production_data_root
    
    @property
    def temp_dir(self) -> Path:
        return self.save_data_path / "temp"

    @property
    def log_file_path(self) -> Path:
        return self.save_data_path / self.log.relative_path

    @property
    def flask_secret_key(self) -> str:
        key = getenv('FLASK_SECRET_KEY')
        if key:
            return key

        if self.debug_mode:
            return "DEBUG_FLASK_SECRET_KEY"

        raise ValueError("Flask secret key is not set. Please set the 'FLASK_SECRET_KEY' environment variable.")

    @property
    def flask_session_cookie_name(self) -> str:
        return (
            self.debug_session_cookie_name
            if self.debug_mode
            else self.session_cookie_name
        )

    @property
    def smtp_host(self) -> str:
        return getenv('SMTP_HOST', '')

    @property
    def smtp_user(self) -> str:
        return getenv('SMTP_USER', '')

    @property
    def smtp_password(self) -> str:
        return getenv('SMTP_PASSWORD', '')

    @property
    def alert_email_to(self) -> str:
        return getenv('ALERT_EMAIL_TO', '')
