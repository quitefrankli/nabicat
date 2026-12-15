"""Logic shared by Tubio's temporary playlists (Discover, Played from search)."""

import binascii
import logging

from datetime import datetime, timezone
from flask import render_template

from web_app.config import ConfigManager
from web_app.auth import cur_user
from web_app.logging_utils import log_event
from web_app.tubio.data_interface import (
    AudioMetadata,
    DataInterface,
    Metadata,
    Playlist,
)
from web_app.tubio.routes.playlists import _track_data, add_track_occurrences


def reserve_audio_metadata(metadata: Metadata, candidate: dict) -> int:
    """Return the crc of the video's metadata, adding an uncached entry if new."""
    video_id = candidate["video_id"]
    for audio in metadata.audios.values():
        if audio.yt_video_id == video_id:
            log_event(
                "tubio",
                "tubio.temporary_metadata_reused",
                crc=audio.crc,
                cached=audio.is_cached,
            )
            return audio.crc

    attempts = ConfigManager().tubio.surprise_crc_collision_attempts
    for attempt in range(attempts):
        discriminator = video_id if attempt == 0 else f"{video_id}:{attempt}"
        crc = binascii.crc32(discriminator.encode())
        if crc in metadata.audios:
            continue
        metadata.audios[crc] = AudioMetadata(
            crc=crc,
            title=candidate.get("title", ""),
            yt_video_id=video_id,
            is_cached=False,
            source_url=ConfigManager().tubio.youtube_watch_url_template.format(
                video_id=video_id
            ),
        )
        log_event(
            "tubio",
            "tubio.temporary_metadata_reserved",
            crc=crc,
            collision_attempt=attempt,
        )
        return crc
    raise RuntimeError("Could not reserve a unique audio identifier")


def temporary_playlist_payload(
    kind: str,
    playlist: Playlist,
    template: str,
    *,
    data: DataInterface,
) -> dict:
    """The playlist as JSON, with its panel rendered from template."""
    metadata = data.get_metadata()
    user_metadata = metadata.users.get(cur_user().id)
    if user_metadata is None:
        tracks = []
    else:
        favourites = set(
            user_metadata.get_playlist(
                ConfigManager().tubio.default_playlist_name
            ).audio_crcs
        )
        tracks = add_track_occurrences([
            _track_data(
                data,
                metadata.audios[crc],
                user_metadata,
                is_favourite=crc in favourites,
            )
            for crc in playlist.audio_crcs
            if crc in metadata.audios
        ])

    missing_count = len(playlist.audio_crcs) - len(tracks)
    log_event(
        "tubio",
        "tubio.temporary_payload_prepared",
        kind=kind,
        tracks=len(tracks),
        missing_metadata=missing_count,
        last_active=playlist.last_active,
    )
    if missing_count:
        log_event(
            "tubio",
            "tubio.temporary_metadata_missing",
            level=logging.WARNING,
            kind=kind,
            missing=missing_count,
        )
    payload = playlist.model_dump(mode="json")
    payload["html"] = render_template(
        template,
        playlist_name=playlist.name,
        playlist_data=tracks,
    )
    return payload


def favourite_temporary_track(
    kind: str,
    storage_key: str,
    crc: int,
    *,
    data: DataInterface,
) -> tuple[Playlist | None, tuple[dict, int] | None]:
    """Add a track of an active temporary playlist to Favourites.

    Returns the updated playlist, or None and the error response to send.
    """
    try:
        with data.edit_metadata() as metadata:
            user_metadata = metadata.users.get(cur_user().id)
            playlist = (
                user_metadata.get_temporary_playlist(storage_key)
                if user_metadata is not None
                else None
            )
            if playlist is None:
                reason = "playlist_not_found"
            elif crc not in playlist.audio_crcs or crc not in metadata.audios:
                reason = "track_not_found"
            else:
                reason = None
            if reason is not None:
                log_event(
                    "tubio",
                    f"tubio.{kind}_favourite_rejected",
                    level=logging.WARNING,
                    crc=crc,
                    reason=reason,
                )
                return None, ({"error": "Track not found"}, 404)
            playlist.last_active = datetime.now(timezone.utc)
            user_metadata.add_to_playlist(
                crc,
                ConfigManager().tubio.default_playlist_name,
            )
            playlist = playlist.model_copy(deep=True)
    except Exception as error:
        log_event(
            "tubio",
            f"tubio.{kind}_favourite_failed",
            level=logging.ERROR,
            crc=crc,
            exc_info=error,
            error_type=type(error).__name__,
        )
        return None, ({"error": "Could not add to Favourites"}, 500)

    log_event("tubio", f"tubio.{kind}_favourite_completed", crc=crc)
    return playlist, None
