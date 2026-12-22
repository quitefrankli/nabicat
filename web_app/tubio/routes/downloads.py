import json
import logging
import re
import time

from flask import Response

from web_app.config import ConfigManager
from web_app.auth import cur_user, limiter, parse_request
from web_app.logging_utils import log_event
from web_app.tubio import tubio_api
from web_app.tubio.audio_downloader import (
    AudioDownloader,
    VideoNotAllowedError,
    clear_download_progress,
    get_download_progress,
    is_valid_progress_id,
)
from web_app.tubio.data_interface import DataInterface
from web_app.tubio.routes.playlists import (
    get_cached_yt_vid_ids,
    library_html,
)


def _library_response(message: str, data: DataInterface) -> dict:
    return {
        'success': True,
        'message': message,
        'library_html': library_html(data),
    }


@tubio_api.route('/youtube_download', methods=['POST'])
@limiter.limit(lambda: ConfigManager().tubio.download_rate_limit)
def youtube_download():
    values = parse_request(require_login=False, require_admin=False)
    video_id = values.get('video_id')
    title = values.get('title')
    progress_id = values.get('progress_id')
    if not video_id or not title:
        log_event(
            "tubio",
            "tubio.download_rejected",
            level=logging.WARNING,
            reason="missing_fields",
        )
        return {'error': 'No video ID or title provided'}, 400
    if not isinstance(video_id, str) or not re.fullmatch(
        ConfigManager().tubio.youtube_video_id_pattern, video_id
    ):
        log_event(
            "tubio",
            "tubio.download_rejected",
            level=logging.WARNING,
            reason="invalid_video_id",
        )
        return {'error': 'Invalid video ID'}, 400
    if not is_valid_progress_id(progress_id):
        log_event(
            "tubio",
            "tubio.download_rejected",
            level=logging.WARNING,
            reason="invalid_progress_id",
        )
        return {'error': 'Invalid download request'}, 400

    user = cur_user()
    if video_id in get_cached_yt_vid_ids(user):
        log_event(
            "tubio",
            "tubio.download_rejected",
            level=logging.INFO,
            reason="already_in_library",
        )
        return {'error': 'Already in playlist', 'type': 'info'}, 400

    data = DataInterface()
    if video_id in get_cached_yt_vid_ids(data=data):
        existing = data.get_audio_metadata(yt_video_id=video_id)
        with data.edit_metadata() as metadata:
            metadata.get_user(user.id).add_to_playlist(existing.crc)
        log_event(
            "tubio",
            "tubio.download_completed",
            crc=existing.crc,
            source="existing_cache",
        )
        return _library_response(f'Added {existing.title} to playlist', data)

    try:
        audio = AudioDownloader.download_youtube_audio(
            video_id, title, user, progress_id=progress_id,
        )
    except VideoNotAllowedError as error:
        log_event(
            "tubio",
            "tubio.download_rejected",
            level=logging.WARNING,
            reason="video_not_allowed",
        )
        return {'error': str(error)}, 400
    except Exception as error:
        log_event(
            "tubio",
            "tubio.download_failed",
            level=logging.ERROR,
            exc_info=error,
            error_type=type(error).__name__,
        )
        return {'error': 'Error converting audio'}, 500

    log_event(
        "tubio",
        "tubio.download_completed",
        crc=getattr(audio, "crc", None),
        source="download",
    )
    return _library_response(f'Audio converted for: {title}', data)


@tubio_api.route('/download_progress/<progress_id>')
@limiter.limit(lambda: ConfigManager().tubio.download_progress_rate_limit)
def download_progress(progress_id: str):
    if not is_valid_progress_id(progress_id):
        return {'error': 'Invalid progress ID'}, 400

    config = ConfigManager().tubio

    def generate():
        deadline = time.monotonic() + config.download_progress_stream_max_s
        while time.monotonic() < deadline:
            progress = get_download_progress(progress_id)
            if progress is None:
                yield f"data: {json.dumps({'status': 'not_found'})}\n\n"
                break

            yield f"data: {json.dumps({
                'status': progress.status,
                'percent': round(progress.percent, 1),
                'error': progress.error,
            })}\n\n"
            if progress.status in ('complete', 'error'):
                clear_download_progress(progress_id)
                break
            time.sleep(config.download_progress_poll_interval_s)

    return Response(
        generate(),
        mimetype='text/event-stream',
        headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'},
    )
