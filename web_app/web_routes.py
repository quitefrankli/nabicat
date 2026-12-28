import json
import logging
import time
import uuid
from pathlib import Path
from urllib.parse import unquote
from xml.sax.saxutils import escape as xml_escape

import flask_login
from flask import Response, abort, current_app, g, redirect, render_template, request, url_for

from web_app.config import ConfigManager
from web_app.data_interface import DataInterface
from web_app.loft import render_scrapbook
from web_app.loft.data_interface import DataInterface as LoftDataInterface
from werkzeug.exceptions import HTTPException

from web_app.error_pages import http_error_response
from web_app.logging_utils import log_event


def _launcher_apps(config: ConfigManager) -> dict:
    """The apps the viewer can use, by group."""
    user = flask_login.current_user
    if user.is_authenticated and user.is_admin:
        return config.launcher_apps | config.launcher_admin_apps
    return config.launcher_apps


def inject_app_name():
    config = ConfigManager()
    app_key = _request_app()
    home_screen_app = config.home_screen_apps.get(app_key)
    default_app = config.home_screen_apps[config.default_home_screen_app]
    return dict(
        app_name="NabiCat",
        home_screen_icon=(home_screen_app or default_app).icon,
        home_screen_manifest_key=app_key if home_screen_app else None,
        theme_color=config.theme_color,
        launcher_apps=_launcher_apps(config),
        cache_browser_max_size_bytes=config.cache_browser_max_size_bytes,
        cache_service_worker_prefix=config.cache_service_worker_prefix,
        cache_service_worker_ready_timeout_ms=config.cache_service_worker_ready_timeout_ms,
        cache_service_worker_message_timeout_ms=config.cache_service_worker_message_timeout_ms,
        cache_service_worker_save_timeout_ms=config.cache_service_worker_save_timeout_ms,
    )

log = logging.getLogger('werkzeug')
log.setLevel(logging.ERROR)

def _has_scanner_path_signature(path: str, config: ConfigManager) -> bool:
    segments = tuple(
        segment
        for segment in unquote(path).casefold().split("/")
        if segment
    )
    return any(
        segment in config.scanner_path_segment_names
        or segment.startswith(config.scanner_path_segment_prefixes)
        for segment in segments
    )


def _request_app() -> str:
    blueprint = request.blueprint or "web"
    return blueprint.split(".", 1)[0].removesuffix("_api")


def _request_log_path() -> str | None:
    app = getattr(g, "request_app", None) or _request_app()
    return None if app in ConfigManager().request_log_path_redacted_apps else request.path


def before_request():
    config = ConfigManager()
    g.request_id = uuid.uuid4().hex
    g.request_started_ns = time.monotonic_ns()
    g.request_app = _request_app()
    # Avoid resolving current_user recursively if a low-level event is emitted
    # while Flask-Login's user loader is still running.
    g.request_user = None
    # Scanner paths abort before normal logging and must remain suppressed.
    g.request_log_suppressed = True
    if (
        request.method.upper() in config.scanner_methods
        or (
            request.url_rule is None
            and _has_scanner_path_signature(request.path, config)
        )
    ):
        abort(404)

    # Auto-login as admin in debug mode.
    if config.debug_mode and not flask_login.current_user.is_authenticated:
        di = DataInterface()
        with di.edit_users() as users:
            user = users.get("admin")
            if user is None:
                user = di.generate_new_user("admin", "admin")
                user.is_admin = True
                users.add(user)
                log_event("account", "account.debug_admin_created", user=user)
        flask_login.login_user(user, remember=True)

    if flask_login.current_user.is_authenticated:
        g.request_user = str(flask_login.current_user.id)
    else:
        g.request_user = None

    g.request_log_suppressed = False

    log_event(
        g.request_app,
        "request.started",
        method=request.method,
        path=_request_log_path(),
        route=request.url_rule.rule if request.url_rule else None,
    )

    # CSRF protection reads the body next, and a streamed one occupies a server
    # thread for as long as it takes to arrive, so turn visitors away first.
    if (
        request.endpoint == config.file_store.streamed_upload_endpoint
        and not flask_login.current_user.is_authenticated
    ):
        return current_app.login_manager.unauthorized()


def after_request(response: Response) -> Response:
    config = ConfigManager()
    request_id = getattr(g, "request_id", None)
    if request_id:
        response.headers[config.request_id_header] = request_id
    for name, value in config.security_headers.items():
        response.headers.setdefault(name, value)

    endpoint = request.endpoint or ""
    is_versioned_static = (
        endpoint.endswith("static")
        and bool(request.args.get("v"))
    )
    is_public_media = (
        endpoint in config.cache_public_media_endpoints
        and response.cache_control.public
    )
    if (
        response.headers.getlist("Set-Cookie")
        or (
            flask_login.current_user.is_authenticated
            and not is_versioned_static
            and not is_public_media
        )
    ):
        response.headers["Cache-Control"] = "private, no-store"

    if not getattr(g, "request_log_suppressed", True):
        status = response.status_code
        if status >= config.request_log_error_status:
            level = logging.ERROR
        elif status >= config.request_log_warning_status:
            level = logging.WARNING
        else:
            level = logging.INFO
        started_ns = getattr(g, "request_started_ns", time.monotonic_ns())
        log_event(
            getattr(g, "request_app", _request_app()),
            "request.completed",
            level=level,
            method=request.method,
            path=_request_log_path(),
            route=request.url_rule.rule if request.url_rule else None,
            status=status,
            duration_ms=round((time.monotonic_ns() - started_ns) / 1_000_000, 3),
        )
    return response


def teardown_request(error: BaseException | None) -> None:
    if (error is None or getattr(g, "request_log_suppressed", True)
            or getattr(g, "request_exception_logged", False)):
        return
    log_event(
        getattr(g, "request_app", _request_app()),
        "request.exception",
        level=logging.ERROR,
        exc_info=error,
        method=request.method,
        path=_request_log_path(),
        route=request.url_rule.rule if request.url_rule else None,
        error_type=type(error).__name__,
    )

def apps():
    return render_template(
        'apps.html',
        build_version=current_app.config["BUILD_VERSION"],
        build_version_is_tag=current_app.config["BUILD_VERSION_IS_TAG"],
    )


@flask_login.login_required
def accounts():
    return render_template('accounts.html')


def home():
    return render_scrapbook()


def legacy_loft_redirect(legacy_path: str):
    target = url_for("loft.index") + legacy_path if legacy_path else url_for("home")
    if request.query_string:
        target += "?" + request.query_string.decode("latin-1")
    return redirect(target, code=308)


def privacy():
    return render_template('privacy.html')


def web_manifest(app_key):
    config = ConfigManager()
    app = config.home_screen_apps.get(app_key)
    if app is None:
        abort(404)
    manifest = {
        "name": app.name,
        "short_name": app.name,
        # The whole site, so signing in stays inside the installed app.
        "scope": "/",
        "display": "standalone",
        "theme_color": config.theme_color,
        "background_color": config.home_screen_background_color,
        "icons": [{
            "src": url_for("static", filename=app.icon),
            "sizes": config.home_screen_icon_size,
            "type": "image/png",
        }],
    }
    if app.start_url:
        manifest["id"] = manifest["start_url"] = app.start_url
    return Response(json.dumps(manifest), mimetype="application/manifest+json")


def service_worker():
    """Serve service worker from root for proper scope"""
    config = ConfigManager()
    source = (Path(current_app.static_folder) / 'service-worker.js').read_text()
    static_prefixes = config.cache_versioned_static_path_prefixes
    source = source.replace(
        '__NABICAT_CACHE_VERSION__',
        json.dumps(config.cache_service_worker_version),
    ).replace(
        '__NABICAT_CACHE_PREFIX__',
        json.dumps(config.cache_service_worker_prefix),
    ).replace(
        '__NABICAT_STATIC_PATH_PREFIXES__',
        json.dumps(static_prefixes),
    ).replace(
        '__NABICAT_PUBLIC_MEDIA_PATH_PREFIXES__',
        json.dumps(config.cache_public_media_path_prefixes),
    ).replace(
        '__NABICAT_OFFLINE_AUDIO_PATH_PREFIXES__',
        json.dumps(config.cache_offline_audio_path_prefixes),
    )
    response = Response(source, mimetype='application/javascript')
    response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    return response

def sitemap():
    cfg = ConfigManager()
    base_url = cfg.site_url.rstrip("/")
    urls = [
        url_for('home'),
        url_for('privacy'),
        url_for('simulations_api.index'),
        url_for('simulations_api.game_of_life'),
        url_for('simulations_api.astar'),
    ]
    for project in LoftDataInterface().get_posts_by_project():
        urls.append(url_for('loft.view_project', project=project.name))
        for post in project.posts:
            urls.append(url_for('loft.view_post', project=project.name, post=post.slug))

    locs = "\n".join(
        f"  <url><loc>{xml_escape(base_url + path)}</loc></url>"
        for path in dict.fromkeys(urls)
    )
    return Response(
        f'<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f'{locs}\n'
        f'</urlset>\n',
        mimetype='application/xml',
    )


def robots_txt():
    config = ConfigManager()
    sitemap_url = f'{config.site_url.rstrip("/")}{url_for("sitemap")}'
    return Response(
        "User-agent: *\n"
        "Allow: /\n"
        f"Sitemap: {sitemap_url}\n",
        mimetype="text/plain",
    )


def register_request_logging(app):
    """Register the request lifecycle hooks.

    Call before extensions that reject requests in their own before_request
    hooks (CSRF, rate limiting) so those rejections are still logged.
    """
    app.before_request(before_request)
    app.after_request(after_request)
    app.teardown_request(teardown_request)


def register_web_routes(app):
    app.register_error_handler(HTTPException, http_error_response)
    app.context_processor(inject_app_name)
    app.add_url_rule("/", view_func=home)
    app.add_url_rule("/apps", view_func=apps)
    app.add_url_rule("/accounts", view_func=accounts)
    app.add_url_rule("/privacy", view_func=privacy)
    app.add_url_rule("/service-worker.js", view_func=service_worker)
    app.add_url_rule("/manifest/<app_key>.webmanifest", view_func=web_manifest)
    app.add_url_rule("/sitemap.xml", view_func=sitemap)
    app.add_url_rule("/robots.txt", view_func=robots_txt)
    legacy_methods = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
    app.add_url_rule("/hammock", view_func=legacy_loft_redirect,
                     defaults={"legacy_path": ""}, methods=legacy_methods, strict_slashes=False)
    app.add_url_rule("/hammock/<path:legacy_path>", view_func=legacy_loft_redirect,
                     methods=legacy_methods)
