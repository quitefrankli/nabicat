import logging
import re

from datetime import datetime, timezone
from flask import redirect, render_template, request, url_for

from web_app.config import ConfigManager
from web_app.auth import cur_user, limiter
from web_app.logging_utils import log_event
from web_app.tubio import tubio_api
from web_app.tubio.audio_downloader import AudioDownloader, VideoTooLongError
from web_app.tubio.data_interface import DataInterface, Playlist
from web_app.tubio.routes.playlists import (
    get_cached_yt_vid_ids,
    get_playlists_data,
)
from web_app.tubio.routes.temporary import (
    favourite_temporary_track,
    reserve_audio_metadata,
    temporary_playlist_payload,
)


def _search_payload(playlist: Playlist, *, data: DataInterface) -> dict:
    return temporary_playlist_payload(
        "search",
        playlist,
        "search_playlist.html",
        data=data,
    )


def _search_panel_html(data: DataInterface) -> str:
    """The active Played from search panel, or "" when there is none."""
    user_metadata = data.get_metadata().users.get(cur_user().id)
    playlist = (
        user_metadata.get_temporary_playlist(
            ConfigManager().tubio.search_playlist_storage_key
        )
        if user_metadata is not None
        else None
    )
    return _search_payload(playlist, data=data)["html"] if playlist else ""


@tubio_api.route('/')
def index():
    data = DataInterface()
    return render_template(
        "index.html",
        playlists=get_playlists_data(cur_user(), data=data),
        search_panel_html=_search_panel_html(data),
    )


@tubio_api.route('/search', methods=['GET', 'POST'])
@limiter.limit(lambda: ConfigManager().tubio.search_rate_limit)
def search():
    if request.method != 'POST':
        return redirect(url_for('.index') + '#search')

    query = request.form.get('youtube_query', '').strip()
    if not query:
        log_event(
            "tubio",
            "tubio.search_rejected",
            level=logging.WARNING,
            reason="empty_query",
        )
        return {'error': 'No search query provided'}, 400

    try:
        page = max(0, int(request.form.get('page', 0)))
    except (TypeError, ValueError):
        page = 0

    try:
        user = cur_user()
        config = ConfigManager().tubio
        search_data = AudioDownloader.search_youtube(
            f"{config.search_prefix}{query}",
            get_cached_yt_vid_ids(user),
            page=page,
            direct_max_duration=(
                config.admin_direct_video_max_length if user.is_admin
                else config.direct_video_max_length
            ),
        )
    except VideoTooLongError as error:
        max_minutes = int(error.max_duration.total_seconds() // 60)
        log_event(
            "tubio",
            "tubio.search_rejected",
            level=logging.WARNING,
            reason="video_too_long",
            max_minutes=max_minutes,
        )
        return {
            'error': f'Video exceeds maximum length of {max_minutes} minutes',
        }, 400
    except Exception as error:
        log_event(
            "tubio",
            "tubio.search_failed",
            level=logging.ERROR,
            exc_info=error,
            error_type=type(error).__name__,
        )
        return {'error': 'Search failed'}, 500

    log_event(
        "tubio",
        "tubio.search_completed",
        page=search_data["page"],
        results=len(search_data["results"]),
        filtered_too_long=search_data.get("filtered_too_long", 0),
    )
    return {
        'results_html': render_template(
            'search_results.html',
            results=search_data['results'],
            page=search_data['page'],
            total_pages=search_data['total_pages'],
            filtered_too_long=search_data.get('filtered_too_long', 0),
            max_video_length_minutes=search_data.get(
                'max_video_length_minutes',
                0,
            ),
        ),
        'page': search_data['page'],
        'total_pages': search_data['total_pages'],
    }


@tubio_api.route('/search/play', methods=['POST'])
@limiter.limit(lambda: ConfigManager().tubio.temporary_media_rate_limit)
def play_search_result():
    cfg = ConfigManager().tubio
    video_id = request.form.get('video_id', '').strip()
    title = request.form.get('title', '').strip()
    if not video_id or not title:
        reason = "missing_fields"
    elif not re.fullmatch(cfg.youtube_video_id_pattern, video_id):
        reason = "invalid_video_id"
    else:
        reason = None
    if reason is not None:
        log_event(
            "tubio",
            "tubio.search_play_rejected",
            level=logging.WARNING,
            reason=reason,
        )
        return {'error': 'Invalid search result'}, 400

    data = DataInterface()
    try:
        with data.edit_metadata() as metadata:
            now = datetime.now(timezone.utc)
            user_metadata = metadata.get_user(cur_user().id)
            playlist = user_metadata.get_temporary_playlist(
                cfg.search_playlist_storage_key,
                now,
            )
            if playlist is None:
                playlist = Playlist(name=cfg.search_playlist_name, last_active=now)
                user_metadata.set_temporary_playlist(
                    cfg.search_playlist_storage_key,
                    playlist,
                )
            crc = reserve_audio_metadata(
                metadata,
                {"video_id": video_id, "title": title},
            )
            replayed = crc in playlist.audio_crcs
            playlist.audio_crcs = [crc] + [
                existing for existing in playlist.audio_crcs if existing != crc
            ]
            del playlist.audio_crcs[cfg.search_playlist_max_tracks:]
            playlist.last_active = now
            playlist = playlist.model_copy(deep=True)
    except Exception as error:
        log_event(
            "tubio",
            "tubio.search_play_failed",
            level=logging.ERROR,
            exc_info=error,
            error_type=type(error).__name__,
        )
        return {'error': 'Could not play this result'}, 500

    try:
        # Drops the audio of songs that fell off the end of the panel.
        data.cleanup_unused_resources()
    except Exception as error:
        log_event(
            "tubio",
            "tubio.search_cleanup_failed",
            level=logging.ERROR,
            exc_info=error,
            error_type=type(error).__name__,
        )

    log_event(
        "tubio",
        "tubio.search_play_completed",
        crc=crc,
        replayed=replayed,
        tracks=len(playlist.audio_crcs),
    )
    return {'crc': crc, 'playlist': _search_payload(playlist, data=data)}


@tubio_api.route('/search/tracks/<int:crc>/favourite', methods=['POST'])
@limiter.limit(lambda: ConfigManager().tubio.temporary_media_rate_limit)
def favourite_search_track(crc: int):
    data = DataInterface()
    playlist, error = favourite_temporary_track(
        "search",
        ConfigManager().tubio.search_playlist_storage_key,
        crc,
        data=data,
    )
    if error is not None:
        return error
    return {
        'success': True,
        'crc': crc,
        'playlist': _search_payload(playlist, data=data),
        'library_html': render_template(
            'playlists.html',
            playlists=get_playlists_data(cur_user(), data=data),
        ),
    }


@tubio_api.route('/suggest', methods=['POST'])
@limiter.limit(lambda: ConfigManager().tubio.suggest_rate_limit)
def suggest():
    query = request.form.get('youtube_query', '').strip()
    if len(query) < ConfigManager().tubio.autocomplete_min_query_len:
        return {'suggestions': []}
    suggestions = AudioDownloader.suggest_queries(query)
    log_event("tubio", "tubio.suggestions_completed", suggestions=len(suggestions))
    return {'suggestions': suggestions}


@tubio_api.route("/client-log", methods=["POST"])
@limiter.limit(lambda: ConfigManager().tubio.client_log_rate_limit)
def client_log():
    config = ConfigManager().tubio
    max_length = config.client_log_max_length
    requested_scope = request.form.get("scope", "")
    scope = requested_scope if requested_scope in config.client_log_scopes else "unknown"
    message = request.form.get("message", "")[:max_length]
    stack = request.form.get("stack", "")[:max_length]
    context = request.form.get("context", "")[:max_length]
    log_event(
        "tubio",
        "tubio.client_error",
        level=logging.ERROR,
        scope=scope,
        message_length=len(message),
        context_present=bool(context),
        stack_present=bool(stack),
    )
    return {"success": True}
