import io
import subprocess
import time
from pathlib import Path

import flask_login
from flask import Flask, Request
from werkzeug.middleware.proxy_fix import ProxyFix

from web_app.config import ConfigManager
from web_app.extensions import bootstrap, csrf


class SetCookieNoStoreMiddleware:
    """Prevent any cookie-setting response from entering browser caches."""

    def __init__(self, wrapped_app):
        self.wrapped_app = wrapped_app

    def __call__(self, environ, start_response):
        def no_store_start_response(status, headers, exc_info=None):
            if any(name.lower() == "set-cookie" for name, _ in headers):
                headers = [
                    (name, value)
                    for name, value in headers
                    if name.lower() != "cache-control"
                ]
                headers.append(("Cache-Control", "private, no-store"))
            return start_response(status, headers, exc_info)

        return self.wrapped_app(environ, no_store_start_response)


class NabicatRequest(Request):
    """Cap every request body before Flask reads it: small by default, larger
    only for the routes that accept uploads."""

    @property
    def max_content_length(self) -> int | None:
        limit = _request_body_limit(self)
        configured_limit = super().max_content_length
        return limit if configured_limit is None else min(configured_limit, limit)

    @max_content_length.setter
    def max_content_length(self, value: int | None) -> None:
        self._max_content_length = value

    def _get_file_stream(self, total_content_length, content_type, filename=None, content_length=None):
        # Werkzeug spools larger files to disk in plaintext. Bodies under the
        # default cap are small enough to keep in memory, so encrypted stores
        # never see their uploads reach disk unencrypted.
        if _request_body_limit(self) == ConfigManager().request_max_bytes:
            return io.BytesIO()
        return super()._get_file_stream(total_content_length, content_type, filename, content_length)


def _request_body_limit(request: Request) -> int:
    config = ConfigManager()
    if request.method != "POST":
        return config.request_max_bytes
    # These check an admin token before reading the body, so there is no session user.
    if request.endpoint == "loft.upload_post":
        return config.loft.gallery_request_max_bytes
    if request.endpoint == "api_api.api_push":
        return config.file_store.admin_quota_bytes + config.request_max_bytes
    # CSRF protection reads the form before the login check runs, so anonymous
    # requests to the upload pages must be capped here.
    user = flask_login.current_user
    if not user.is_authenticated:
        return config.request_max_bytes
    if request.endpoint in config.loft.gallery_upload_endpoints:
        return config.loft.gallery_request_max_bytes
    # Upload caps leave room for multipart or gzip framing; the quota check
    # itself runs on the stored size once the upload is read.
    if request.endpoint == "file_store.upload_file":
        quota = (
            config.file_store.admin_quota_bytes
            if user.has_elevated_access()
            else config.file_store.non_admin_quota_bytes
        )
        return quota + config.request_max_bytes
    if request.endpoint == "tubio.upload_audio":
        return config.tubio.upload_max_bytes
    return config.request_max_bytes


def _git(*args: str) -> str:
    """Return the output of a git command in the checkout, or "" if it fails."""
    try:
        return subprocess.check_output(
            ["git", *args],
            cwd=Path(__file__).resolve().parent.parent,
            stderr=subprocess.DEVNULL,
            timeout=ConfigManager().git_command_timeout_s,
        ).decode().strip()
    except Exception:
        return ""


def _load_static_version() -> str:
    """Use the deployed commit as the asset cache key, even between tags."""
    return _git("rev-parse", "HEAD") or str(int(time.time()))


def _load_build_version() -> tuple[str, bool]:
    """Display the nearest reachable tag, falling back to the commit SHA."""
    tag = _git("describe", "--tags", "--abbrev=0", "HEAD")
    return (tag, True) if tag else (_load_static_version(), False)


BUILD_VERSION, BUILD_VERSION_IS_TAG = _load_build_version()
STATIC_VERSION = _load_static_version()


def _add_static_version(endpoint, values):
    if endpoint and endpoint.endswith('static') and 'v' not in values:
        values['v'] = STATIC_VERSION


def create_app(config=None) -> Flask:
    """Build an application with independent Flask configuration and routes."""
    from web_app.auth import init_auth
    from web_app.blueprint_registration import register_all_blueprints
    from web_app.web_routes import register_request_logging, register_web_routes

    application = Flask(__name__)
    application.request_class = NabicatRequest
    application.wsgi_app = SetCookieNoStoreMiddleware(
        ProxyFix(application.wsgi_app, x_for=1, x_proto=1)
    )
    cfg = ConfigManager()
    application.config.update(
        BUILD_VERSION=BUILD_VERSION,
        BUILD_VERSION_IS_TAG=BUILD_VERSION_IS_TAG,
        PERMANENT_SESSION_LIFETIME=cfg.session_lifetime,
        WTF_CSRF_TIME_LIMIT=cfg.csrf_time_limit_s,
        SESSION_COOKIE_NAME=cfg.flask_session_cookie_name,
        SESSION_COOKIE_SECURE=True,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        REMEMBER_COOKIE_DURATION=cfg.session_lifetime,
        REMEMBER_COOKIE_SECURE=True,
        REMEMBER_COOKIE_HTTPONLY=True,
        REMEMBER_COOKIE_SAMESITE="Lax",
    )
    if config is not None:
        application.config.from_mapping(config)
    application.url_defaults(_add_static_version)
    bootstrap.init_app(application)
    register_request_logging(application)
    csrf.init_app(application)
    init_auth(application)
    register_all_blueprints(application)
    register_web_routes(application)
    return application


# Retain the WSGI application used by existing entry points and scripts.
app = create_app()
