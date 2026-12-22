import binascii
import subprocess

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO
from datetime import datetime, timedelta, timezone
from pydantic import BaseModel
from pydantic import Field
from copy import deepcopy

from web_app.data_interface import DataClass, DataInterface as BaseDataInterface, OrphanScan
from web_app.users import User
from web_app.config import ConfigManager
from web_app.logging_utils import log_event


class UploadRejectedError(Exception):
    """An upload that cannot become a track; its message is shown to the user."""

    def __init__(self, message: str, *, reason: str):
        super().__init__(message)
        self.reason = reason


class Playlist(BaseModel):
    name: str
    audio_crcs: list[int] = Field(default_factory=list)
    # Set only on temporary playlists (Discover, Played from search), which
    # expire after a period of inactivity. None marks a regular playlist.
    last_active: datetime | None = None

    def is_expired(self, now: datetime | None = None) -> bool:
        """True for a temporary playlist that has been inactive too long."""
        if self.last_active is None:
            return False
        last_active = self.last_active
        if last_active.tzinfo is None:
            last_active = last_active.replace(tzinfo=timezone.utc)
        cutoff = (now or datetime.now(timezone.utc)) - timedelta(
            seconds=ConfigManager().tubio.temporary_playlist_inactivity_ttl_s
        )
        return last_active < cutoff

class PlaybackTrim(BaseModel):
    start_s: float = 0
    end_s: float = 0

class UserMetadata(BaseModel):
    user_id: str
    playlists: dict[str, Playlist] = Field(default_factory=dict)
    playback_trims: dict[int, PlaybackTrim] = Field(default_factory=dict)

    def add_to_playlist(
        self,
        audio_crc: int,
        playlist_name: str | None = None,
    ) -> None:
        playlist = self.get_playlist(playlist_name)
        if audio_crc not in playlist.audio_crcs:
            playlist.audio_crcs.append(audio_crc)

    def remove_from_regular_playlists(self, audio_crc: int) -> None:
        for playlist in self.get_playlists():
            playlist.audio_crcs = [
                crc for crc in playlist.audio_crcs if crc != audio_crc
            ]

    def get_playlist(self, playlist_name: str | None = None) -> Playlist:
        playlist_name = (
            playlist_name or ConfigManager().tubio.default_playlist_name
        )
        if playlist_name not in self.playlists:
            self.playlists[playlist_name] = Playlist(name=playlist_name)
        
        return self.playlists[playlist_name]
    
    def get_regular_playlist(self, playlist_name: str) -> Playlist | None:
        playlist = self.playlists.get(playlist_name)
        return playlist if playlist is not None and playlist.last_active is None else None

    def get_playlists(self) -> list[Playlist]:
        return [
            playlist
            for playlist in self.playlists.values()
            if playlist.last_active is None
        ]

    def get_temporary_playlist(
        self,
        storage_key: str,
        now: datetime | None = None,
    ) -> Playlist | None:
        """The active temporary playlist stored under storage_key, if any."""
        playlist = self.playlists.get(storage_key)
        if (
            playlist is None
            or playlist.last_active is None
            or playlist.is_expired(now)
        ):
            return None
        return playlist

    def set_temporary_playlist(self, storage_key: str, playlist: Playlist) -> None:
        if playlist.last_active is None:
            raise ValueError("A temporary playlist requires last_active")
        self.playlists[storage_key] = playlist

    def pop_temporary_playlist(
        self,
        storage_key: str,
        now: datetime | None = None,
    ) -> Playlist | None:
        """Remove and return the active temporary playlist under storage_key."""
        playlist = self.get_temporary_playlist(storage_key, now)
        if playlist is not None:
            del self.playlists[storage_key]
        return playlist

    def _accessible_playlists(self, audio_crc: int, now: datetime | None = None) -> list[Playlist]:
        """The regular and active temporary playlists holding the track."""
        return [
            playlist
            for playlist in self.playlists.values()
            if audio_crc in playlist.audio_crcs and not playlist.is_expired(now)
        ]

    def can_access(self, audio_crc: int) -> bool:
        """Read-only touch_accessible, for requests that don't count as use."""
        return bool(self._accessible_playlists(audio_crc))

    def touch_accessible(self, audio_crc: int, now: datetime | None = None) -> bool:
        """Whether this user may use the track, marking temporary use as activity.

        A track is accessible when it is in a regular playlist or in an active
        temporary playlist; every active temporary playlist holding it has its
        last_active refreshed. Call inside edit_metadata() so that is saved.
        """
        now = now or datetime.now(timezone.utc)
        playlists = self._accessible_playlists(audio_crc, now)
        for playlist in playlists:
            if playlist.last_active is not None:
                playlist.last_active = now
        return bool(playlists)

    def set_playback_trim(self, audio_crc: int, start_s: float, end_s: float) -> None:
        if start_s == 0 and end_s == 0:
            self.playback_trims.pop(audio_crc, None)
        else:
            self.playback_trims[audio_crc] = PlaybackTrim(start_s=start_s, end_s=end_s)

    def get_playback_trim(self, audio_crc: int) -> PlaybackTrim:
        return self.playback_trims.get(audio_crc, PlaybackTrim())

class AudioMetadata(BaseModel):
    # this is also the filename to be saved on disk
    # technically it's possible to have multiple audios with the same crc
    # but the chances of such collision are extremely low
    crc: int
    title: str
    yt_video_id: str = ''  # optional, if the audio is from YouTube
    is_cached: bool = False
    source_url: str = ''  # original source URL (e.g. YouTube URL)

class Metadata(BaseModel):
    # username -> UserMetadata
    users: dict[str, UserMetadata] = Field(default_factory=dict)
    # audio crc -> AudioMetadata
    audios: dict[int, AudioMetadata] = Field(default_factory=dict)

    def get_user(self, user_id: str) -> UserMetadata:
        """Get-or-create this user's slice. Use inside an edit_metadata() block
        so the mutation is persisted under the lock."""
        if user_id not in self.users:
            self.users[user_id] = UserMetadata(user_id=user_id)
        return self.users[user_id]

class DataInterface(BaseDataInterface):
    data_class = DataClass.ENCRYPTED

    def __init__(self) -> None:
        super().__init__()
        self.app_dir = ConfigManager().save_data_path / "tubio"
        self.app_audio_dir = self.app_dir / "audio"
        self.app_thumbnails_dir = self.app_dir / "thumbnails"
        self.app_metadata_file = self.app_dir / "metadata.json"

    def get_metadata(self) -> Metadata:
        """Read-only load. For mutations use edit_metadata() so the write is locked."""
        return self.load_model(self.app_metadata_file, Metadata) or Metadata()

    def edit_metadata(self):
        """Transactional edit of the shared tubio metadata blob.

        `with di.edit_metadata() as metadata: metadata.get_user(uid)...` — locks
        the file, loads fresh, saves on clean exit (only if changed). Because
        the blob is shared across all users, this is a global lock.
        """
        return self.edit_model(self.app_metadata_file, Metadata)

    def store_directory(self) -> Path:
        return self.app_dir

    def get_user_metadata(self, user: User) -> UserMetadata:
        """Read-only per-user slice. For mutations use edit_metadata() +
        metadata.get_user(user.id)."""
        return self.get_metadata().get_user(user.id)

    def get_audio_metadata(self, crc: int|None = None, yt_video_id: str|None = None) -> AudioMetadata:
        if not ((crc is None) ^ (yt_video_id is None)):
            raise ValueError("Either crc or yt_video_id must be provided, but not both.")
        
        metadata = self.get_metadata()
        if crc is not None:
            if crc not in metadata.audios:
                raise ValueError(f"Audio with crc {crc} does not exist.")
            return metadata.audios[crc]
        else:
            for audio in metadata.audios.values():
                if audio.yt_video_id == yt_video_id:
                    return audio
            raise ValueError(f"Audio with yt_video_id {yt_video_id} does not exist.")
        
    @staticmethod
    def _run_media_command(cmd: list[str], timeout_s: float) -> str:
        try:
            return subprocess.run(
                cmd, capture_output=True, text=True, timeout=timeout_s, check=True,
            ).stdout
        except subprocess.TimeoutExpired:
            raise UploadRejectedError(
                "That file takes too long to convert. Try a shorter one.",
                reason="conversion_timeout",
            ) from None
        except subprocess.CalledProcessError:
            raise UploadRejectedError(
                "That file could not be read as audio.", reason="unreadable_audio",
            ) from None

    def _transcode_upload(self, source: Path, ext: str, output: Path) -> None:
        """Convert source to m4a, refusing audio over the maximum duration.

        The source's own duration can't be trusted, so at most a second more
        than the limit is converted and the result is measured.
        """
        config = ConfigManager().tubio
        max_s = config.upload_max_duration.total_seconds()
        self._run_media_command([
            "ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-y",
            "-protocol_whitelist", "file", "-f", ext, "-i", str(source),
            "-map", "0:a:0", "-map_metadata", "-1", "-t", str(max_s + 1),
            "-b:a", config.upload_transcode_bitrate,
            "-f", config.upload_transcode_format, str(output),
        ], config.upload_transcode_timeout_s)
        duration_s = float(self._run_media_command([
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "csv=p=0", str(output),
        ], config.upload_probe_timeout_s))
        if duration_s > max_s:
            raise UploadRejectedError(
                f"Uploads can be at most {max_s / 3600:g} hours long.",
                reason="audio_too_long",
            )

    @contextmanager
    def _staged_upload(self, stream: BinaryIO, ext: str) -> Iterator[tuple[int, Path]]:
        """Yield the upload's CRC and its audio as m4a, in a file that lasts for the block."""
        stem = self.app_audio_dir / f"upload-{self.generate_random_string()}"
        source, staged = stem.with_suffix(f".source.{ext}"), stem.with_suffix(".m4a")
        try:
            self.atomic_write(source, stream=stream)
            crc = 0
            with source.open("rb") as uploaded:
                while chunk := uploaded.read(ConfigManager().atomic_write_chunk_size):
                    crc = binascii.crc32(chunk, crc)
            if ext == "m4a":
                source.replace(staged)
            else:
                self._transcode_upload(source, ext, staged)
            yield crc, staged
        finally:
            source.unlink(missing_ok=True)
            staged.unlink(missing_ok=True)

    def save_upload(
        self,
        user: User,
        title: str,
        stream: BinaryIO,
        ext: str,
        playlist_name: str | None = None,
    ) -> tuple[int, str]:
        """Store an uploaded file as a track in one of the user's playlists.

        Returns its crc and the playlist's name: the default one if playlist_name
        doesn't exist. Uploading a file the user already has reuses its track.
        """
        with self._staged_upload(stream, ext) as (content_crc, staged):
            # One edit adds the track and its playlist entry, so that a concurrent
            # cleanup never sees the track unreferenced.
            with self.edit_metadata() as metadata:
                user_metadata = metadata.get_user(user.id)
                crc = self._upload_crc(metadata, user_metadata, content_crc)
                if crc not in metadata.audios:
                    staged.replace(self.audio_file(crc))
                    metadata.audios[crc] = AudioMetadata(crc=crc, title=title, is_cached=True)
                target = (
                    user_metadata.get_regular_playlist(playlist_name) if playlist_name else None
                ) or user_metadata.get_playlist()
                user_metadata.add_to_playlist(crc, target.name)
                return crc, target.name

    @staticmethod
    def _upload_crc(metadata: Metadata, user_metadata: UserMetadata, content_crc: int) -> int:
        """The crc for an upload: its content's, unless a track the user can't
        access has it. CRCs are easy to forge, so a match must not grant access."""
        for attempt in range(ConfigManager().tubio.crc_collision_attempts):
            crc = binascii.crc32(f":{attempt}".encode(), content_crc) if attempt else content_crc
            if crc not in metadata.audios or user_metadata.can_access(crc):
                return crc
        raise RuntimeError("Could not reserve a unique audio identifier")

    def get_audio_path(self, crc: int, metadata: Metadata|None = None) -> Path:
        metadata = self.get_metadata() if metadata is None else metadata
        if crc not in metadata.audios:
            raise ValueError(f"Audio with crc {crc} does not exist.")

        return self.audio_file(crc)

    def audio_file(self, crc: int) -> Path:
        """Where the track's audio is stored, whether or not it exists."""
        return self.app_audio_dir / f"{crc}.m4a"

    def get_thumbnail_path(self, crc: int) -> Path:
        return self.app_thumbnails_dir / f"{crc}.jpg"

    def save_thumbnail(self, crc: int, thumbnail_data: bytes) -> None:
        self.app_thumbnails_dir.mkdir(parents=True, exist_ok=True)
        thumbnail_path = self.get_thumbnail_path(crc)
        with open(thumbnail_path, 'wb') as f:
            f.write(thumbnail_data)

    def has_thumbnail(self, crc: int) -> bool:
        return self.get_thumbnail_path(crc).exists()

    def orphan_metadata_path(self) -> Path:
        return self.app_metadata_file

    def orphan_scan(self) -> OrphanScan:
        audios = self.get_metadata().audios
        audio_paths = {crc: self.audio_file(crc) for crc in audios}
        return OrphanScan(
            directories=(self.app_audio_dir, self.app_thumbnails_dir),
            referenced=frozenset(audio_paths.values()) | {self.get_thumbnail_path(crc) for crc in audios},
            required=frozenset(audio_paths[crc] for crc, audio in audios.items() if audio.is_cached),
        )

    def delete_user_data(self, user: User) -> None:
        with self.edit_metadata() as metadata:
            if user.id not in metadata.users:
                return
            metadata.users.pop(user.id)
        self.cleanup_unused_resources()

    def cleanup_unused_resources(
        self,
        now: datetime | None = None,
    ) -> None:
        """Expire temporary playlists and remove their unreferenced media."""
        now = now or datetime.now(timezone.utc)
        expired_playlists = 0
        unused_crcs: set[int] = set()

        with self.edit_metadata() as metadata:
            for user_metadata in metadata.users.values():
                for key, playlist in list(user_metadata.playlists.items()):
                    if playlist.is_expired(now):
                        user_metadata.playlists.pop(key)
                        expired_playlists += 1

            used_crcs = {
                crc
                for user_metadata in metadata.users.values()
                for playlist in user_metadata.playlists.values()
                for crc in playlist.audio_crcs
            }
            unused_crcs = set(metadata.audios) - used_crcs
            for crc in unused_crcs:
                metadata.audios.pop(crc)
            for user_metadata in metadata.users.values():
                for crc in unused_crcs:
                    user_metadata.playback_trims.pop(crc, None)

        for crc in unused_crcs:
            self.atomic_delete(self.audio_file(crc))
            self.atomic_delete(self.get_thumbnail_path(crc))
            log_event("tubio", "tubio.unused_audio_deleted", crc=crc)

        log_event(
            "tubio",
            "tubio.temporary_playlist_cleanup_completed",
            removed=expired_playlists,
        )
        log_event(
            "tubio",
            "tubio.unused_track_cleanup_completed",
            removed=len(unused_crcs),
        )

    def backup_data(self, backup_dir: Path) -> None:
        tubio_backup_dir = backup_dir / "tubio"
        self.ensure_private_directory(tubio_backup_dir)
        audio_backup_dir = tubio_backup_dir / "audio"
        self.ensure_private_directory(audio_backup_dir)
        
        metadata = deepcopy(self.get_metadata())
        for user_metadata in metadata.users.values():
            user_metadata.playlists = {
                key: playlist
                for key, playlist in user_metadata.playlists.items()
                if playlist.last_active is None
            }
        durable_crcs = {
            crc
            for user_metadata in metadata.users.values()
            for playlist in user_metadata.playlists.values()
            for crc in playlist.audio_crcs
        }
        metadata.audios = {
            crc: audio
            for crc, audio in metadata.audios.items()
            if crc in durable_crcs
        }
        for audio in metadata.audios.values():
            if audio.yt_video_id:
                audio.is_cached = False
            else:
                # only copy files that cannot be easily redownloaded from yt
                self._copy_private_file(self.get_audio_path(audio.crc, metadata),
                             audio_backup_dir / f"{audio.crc}.m4a")

        self._save_model(
            tubio_backup_dir / "metadata.json",
            metadata,
            store_path=self.app_metadata_file,
        )
