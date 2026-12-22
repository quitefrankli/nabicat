import logging
import math
import secrets
import time

from pathlib import Path
from flask import Response, flash, redirect, request, send_file, url_for

from web_app.config import ConfigManager
from web_app.auth import cur_user, limiter
from web_app.logging_utils import log_event
from web_app.redis_client import get_redis
from web_app.tubio import tubio_api
from web_app.tubio.audio_downloader import AudioDownloader, VideoNotAllowedError
from web_app.tubio.data_interface import AudioMetadata, DataInterface, UploadRejectedError
from web_app.tubio.routes.playlists import accessible_audio, library_html


def _claim_key(crc: int) -> str:
    return ConfigManager().tubio.surprise_cache_redis_prefix + str(crc)


def _ensure_cached(data: DataInterface, audio: AudioMetadata) -> bool:
    """Download the track's audio if it isn't on the server.

    Returns False, without downloading, while another request is doing so.
    """
    crc = audio.crc
    if data.audio_file(crc).exists():
        if not audio.is_cached:
            with data.edit_metadata() as metadata:
                if crc in metadata.audios:
                    metadata.audios[crc].is_cached = True
            log_event(
                "tubio", "tubio.cache_metadata_repaired",
                level=logging.WARNING, crc=crc,
            )
        return True

    cfg = ConfigManager().tubio
    token = secrets.token_urlsafe(cfg.surprise_cache_claim_token_bytes).encode()
    redis = get_redis()
    if not redis.set(_claim_key(crc), token, nx=True, ex=cfg.surprise_cache_claim_ttl_s):
        return False
    try:
        # Another request may have finished between the check above and the claim.
        if not data.audio_file(crc).exists():
            AudioDownloader.cache_youtube_audio(
                audio, max_duration=cfg.direct_video_limit(cur_user().is_admin),
            )
    finally:
        if redis.get(_claim_key(crc)) == token:
            redis.delete(_claim_key(crc))
    return True


def _playable_audio(
    data: DataInterface, crc: int,
) -> tuple[AudioMetadata | None, tuple[str, int] | None]:
    """The track with its audio on the server, downloading it if needed.

    Returns None and an (error message, status) when it can't be played.
    """
    audio = accessible_audio(data, crc)
    if audio is None:
        reason, error, failure = "not_found", None, ("Audio not found", 404)
    else:
        cfg = ConfigManager().tubio
        deadline = time.monotonic() + cfg.audio_cache_wait_s
        try:
            while not (cached := _ensure_cached(data, audio)) and time.monotonic() < deadline:
                time.sleep(cfg.audio_cache_wait_poll_s)
            if cached:
                return audio, None
            reason, error, failure = "in_progress", None, ("Audio is still being converted", 503)
        except Exception as caught:
            reason, error, failure = "conversion_failed", caught, ("Could not convert this track", 500)
    log_event(
        "tubio", "tubio.audio_serve_failed", level=logging.WARNING,
        crc=crc, reason=reason, exc_info=error,
        error_type=type(error).__name__ if error else None,
    )
    return None, failure


@tubio_api.route('/upload', methods=['POST'])
@limiter.limit(lambda: ConfigManager().tubio.upload_rate_limit)
def upload_audio():
    uploaded_file = request.files.get('audio_file')
    if uploaded_file is None or not uploaded_file.filename:
        reason = "no_file" if uploaded_file is None else "empty_filename"
        log_event(
            "tubio",
            "tubio.upload_rejected",
            level=logging.WARNING,
            reason=reason,
        )
        flash('No file selected.', 'error')
        return redirect(url_for('.index'))

    file_ext = Path(uploaded_file.filename).suffix.lower()[1:]
    allowed_extensions = set(ConfigManager().tubio.upload_allowed_extensions)
    if file_ext not in allowed_extensions:
        log_event(
            "tubio",
            "tubio.upload_rejected",
            level=logging.WARNING,
            reason="unsupported_format",
            file_ext=file_ext,
        )
        flash(
            f"Unsupported file format: {file_ext}. Allowed: {', '.join(allowed_extensions)}",
            "error",
        )
        return redirect(url_for('.index'))

    playlist_name = request.form.get('playlist_name', '').strip() or None
    data = DataInterface()
    user_metadata = data.get_metadata().users.get(cur_user().id)
    if playlist_name and (
        user_metadata is None or user_metadata.get_regular_playlist(playlist_name) is None
    ):
        log_event(
            "tubio",
            "tubio.upload_rejected",
            level=logging.WARNING,
            reason="unknown_playlist",
        )
        flash('That playlist no longer exists.', 'error')
        return redirect(url_for('.index'))

    title = request.form.get('audio_title', '').strip() or Path(
        uploaded_file.filename
    ).stem
    try:
        crc, saved_to = data.save_upload(
            cur_user(), title, uploaded_file.stream, file_ext, playlist_name,
        )
    except UploadRejectedError as error:
        log_event(
            "tubio",
            "tubio.upload_rejected",
            level=logging.WARNING,
            reason=error.reason,
            file_ext=file_ext,
        )
        flash(str(error), 'error')
        return redirect(url_for('.index'))
    except Exception as error:
        log_event(
            "tubio",
            "tubio.upload_failed",
            level=logging.ERROR,
            exc_info=error,
            error_type=type(error).__name__,
        )
        flash('Error uploading audio. Please try again.', 'error')
        return redirect(url_for('.index'))

    log_event(
        "tubio", "tubio.upload_completed",
        crc=crc, file_ext=file_ext,
        default_playlist=saved_to == ConfigManager().tubio.default_playlist_name,
    )
    flash(f'Successfully uploaded: {title}', 'success')
    return redirect(url_for('.index'))


@tubio_api.route('/audio/<int:crc>')
@limiter.limit(lambda: ConfigManager().tubio.audio_serve_rate_limit)
def serve_audio(crc: int):
    data = DataInterface()
    audio, failure = _playable_audio(data, crc)
    if audio is None:
        message, status = failure
        return {'error': message}, status
    return _range_response(
        data.get_audio_path(crc),
        etag=str(crc),
        download_name=f"{crc}.m4a",
    )


def _range_response(file_path: Path, etag: str, download_name: str) -> Response:
    file_size = file_path.stat().st_size
    log_event(
        "tubio",
        "tubio.audio_served",
        path=file_path.name,
        bytes=file_size,
        range_requested=request.headers.get("Range") is not None,
    )
    response = send_file(
        file_path,
        mimetype="audio/mp4",
        as_attachment=False,
        download_name=download_name,
        conditional=True,
        etag=etag,
    )
    response.headers["Accept-Ranges"] = "bytes"
    response.cache_control.max_age = ConfigManager().cache_max_age
    response.cache_control.public = True
    return response


@tubio_api.route('/audio/<int:crc>/download')
def download_audio(crc: int):
    data = DataInterface()
    audio, failure = _playable_audio(data, crc)
    if audio is None:
        flash(f'{failure[0]}.', 'error')
        return redirect(url_for('.index'))

    safe_title = "".join(
        char for char in audio.title if char.isalnum() or char in " _-"
    ).strip() or str(crc)
    return send_file(
        data.get_audio_path(crc),
        mimetype='audio/mp4',
        as_attachment=True,
        download_name=f"{safe_title}.m4a",
    )


@tubio_api.route('/audio/<int:crc>/trim', methods=['POST'])
def trim_audio(crc: int):
    try:
        trim_start_s = float(request.form.get('trim_start_s', 0))
        trim_end_s = float(request.form.get('trim_end_s', 0))
    except (TypeError, ValueError):
        log_event(
            "tubio", "tubio.trim_rejected", level=logging.WARNING,
            crc=crc, reason="invalid_values",
        )
        return {'error': 'Trim values must be valid numbers'}, 400
    if not math.isfinite(trim_start_s) or not math.isfinite(trim_end_s):
        log_event(
            "tubio", "tubio.trim_rejected", level=logging.WARNING,
            crc=crc, reason="non_finite_values",
        )
        return {'error': 'Trim values must be finite numbers'}, 400
    if trim_start_s < 0 or trim_end_s < 0:
        log_event(
            "tubio", "tubio.trim_rejected", level=logging.WARNING,
            crc=crc, reason="negative_values",
        )
        return {'error': 'Trim values cannot be negative'}, 400

    data = DataInterface()
    try:
        with data.edit_metadata() as metadata:
            audio = metadata.audios.get(crc)
            if audio is None:
                log_event(
                    "tubio", "tubio.trim_rejected", level=logging.WARNING,
                    crc=crc, reason="audio_not_found",
                )
                return {'error': 'Audio not found'}, 404
            user_metadata = metadata.users.get(cur_user().id)
            if user_metadata is None or not user_metadata.touch_accessible(crc):
                log_event(
                    "tubio", "tubio.trim_rejected", level=logging.WARNING,
                    crc=crc, reason="not_owned",
                )
                return {'error': 'Audio not found in your playlists'}, 404
            user_metadata.set_playback_trim(crc, trim_start_s, trim_end_s)
    except Exception as error:
        log_event(
            "tubio",
            "tubio.trim_failed",
            level=logging.ERROR,
            crc=crc,
            exc_info=error,
            error_type=type(error).__name__,
        )
        return {'error': 'Could not save playback boundaries'}, 500

    log_event("tubio", "tubio.trim_completed", crc=crc)
    return {
        'success': True,
        'trim_start_s': trim_start_s,
        'trim_end_s': trim_end_s,
        'message': f'Updated playback range: {audio.title}',
        'library_html': library_html(data),
    }


@tubio_api.route('/thumbnail/<int:crc>')
def serve_thumbnail(crc: int):
    data = DataInterface()
    user_metadata = data.get_metadata().users.get(cur_user().id)
    thumbnail_path = data.get_thumbnail_path(crc)
    if (
        user_metadata is None
        or not user_metadata.can_access(crc)
        or not thumbnail_path.exists()
    ):
        return '', 404
    response = send_file(thumbnail_path, mimetype='image/jpeg')
    response.cache_control.max_age = ConfigManager().cache_max_age
    response.cache_control.public = True
    response.set_etag(str(crc))
    return response


@tubio_api.route('/resync/<int:crc>', methods=['POST'])
@limiter.limit(lambda: ConfigManager().tubio.resync_rate_limit)
def resync_audio(crc: int):
    data = DataInterface()
    audio = accessible_audio(data, crc)
    if audio is None:
        log_event(
            "tubio", "tubio.resync_rejected", level=logging.WARNING,
            crc=crc, reason="audio_not_found",
        )
        return {'error': 'Audio not found'}, 404
    if not audio.yt_video_id:
        log_event(
            "tubio", "tubio.resync_rejected", level=logging.WARNING,
            crc=crc, reason="not_youtube",
        )
        return {'error': 'Track was not converted from YouTube'}, 400

    try:
        # Replaces the audio only once the download succeeds.
        AudioDownloader.download_youtube_audio(
            audio.yt_video_id,
            audio.title,
            cur_user(),
            crc=audio.crc,
        )
    except VideoNotAllowedError as error:
        log_event(
            "tubio", "tubio.resync_rejected", level=logging.WARNING,
            crc=crc, reason="video_not_allowed",
        )
        return {'error': str(error)}, 400
    except Exception as error:
        log_event(
            "tubio",
            "tubio.resync_failed",
            level=logging.ERROR,
            crc=crc,
            exc_info=error,
            error_type=type(error).__name__,
        )
        return {'error': 'Error resyncing audio'}, 500

    log_event("tubio", "tubio.resync_completed", crc=crc)
    return {
        'success': True,
        'message': f'Resynced: {audio.title}',
        'library_html': library_html(data),
    }


@tubio_api.route('/delete_audio/<int:crc>', methods=['POST'])
def delete_audio(crc: int):
    data = DataInterface()
    try:
        with data.edit_metadata() as metadata:
            user_metadata = metadata.users.get(cur_user().id)
            regular_playlists = (
                user_metadata.get_playlists()
                if user_metadata is not None
                else []
            )
            if not any(crc in playlist.audio_crcs for playlist in regular_playlists):
                log_event(
                    "tubio",
                    "tubio.audio_delete_rejected",
                    level=logging.WARNING,
                    crc=crc,
                    reason="not_owned",
                )
                return {'error': 'Audio not found in your playlists'}, 404

            user_metadata.remove_from_regular_playlists(crc)
            user_metadata.playback_trims.pop(crc, None)
            resource_retained = any(
                crc in playlist.audio_crcs
                for other_user in metadata.users.values()
                for playlist in other_user.playlists.values()
            )
        if not resource_retained:
            data.cleanup_unused_resources()
    except Exception as error:
        log_event(
            "tubio",
            "tubio.audio_delete_failed",
            level=logging.ERROR,
            crc=crc,
            exc_info=error,
            error_type=type(error).__name__,
        )
        return {'error': 'Error deleting audio'}, 500

    log_event(
        "tubio",
        "tubio.audio_deleted",
        crc=crc,
        resource_retained=resource_retained,
    )
    return {'success': True, 'library_html': library_html(data)}


@tubio_api.route("/audio/<int:crc>/cache", methods=["POST"])
@limiter.limit(lambda: ConfigManager().tubio.temporary_media_rate_limit)
def cache_audio(crc: int):
    data = DataInterface()
    audio = accessible_audio(data, crc)
    if audio is None:
        log_event(
            "tubio", "tubio.cache_rejected", level=logging.WARNING,
            crc=crc, reason="not_found",
        )
        return {"error": "Audio not found"}, 404

    try:
        cached = _ensure_cached(data, audio)
    except VideoNotAllowedError as error:
        log_event(
            "tubio", "tubio.cache_rejected", level=logging.WARNING,
            crc=crc, reason="video_not_allowed",
        )
        return {"error": str(error)}, 400
    except Exception as error:
        log_event(
            "tubio", "tubio.cache_failed", level=logging.ERROR,
            crc=crc, exc_info=error, error_type=type(error).__name__,
        )
        return {"error": "Could not convert this track"}, 500
    if not cached:
        log_event("tubio", "tubio.cache_in_progress", crc=crc)
        return {"success": False, "is_cached": False, "status": "in_progress"}, 202

    log_event("tubio", "tubio.cache_completed", crc=crc)
    return {"success": True, "is_cached": True}
