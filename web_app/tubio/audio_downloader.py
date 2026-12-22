import requests
import re
import json
import logging
import yt_dlp
import binascii

from dataclasses import dataclass
from pathlib import Path
from datetime import timedelta

from web_app.config import ConfigManager
from web_app.redis_client import get_redis
from web_app.tubio.data_interface import AudioMetadata, DataInterface
from web_app.users import User
from web_app.logging_utils import log_event


class VideoTooLongError(Exception):
    """Raised when a video exceeds the maximum allowed length."""
    def __init__(self, video_id: str, duration: timedelta, max_duration: timedelta):
        self.video_id = video_id
        self.duration = duration
        self.max_duration = max_duration
        super().__init__(
            f"Video {video_id} is too long ({duration} > {max_duration})"
        )


class VideoNotAllowedError(Exception):
    """Raised when yt-dlp skips a live or over-long video. Its message is shown
    to the user, so it must not name the video."""
    def __init__(self, max_duration: timedelta):
        max_minutes = int(max_duration.total_seconds() // 60)
        super().__init__(
            f"Video is live or exceeds the maximum length of {max_minutes} minutes"
        )


class YouTubeRequestError(Exception):
    """A failed request, without its URL: that can hold a search, title or video ID."""


@dataclass
class DownloadProgress:
    """Redis-backed progress shared by all gunicorn workers."""

    progress_id: str
    percent: float = 0.0
    status: str = "starting"
    error: str | None = None

    @classmethod
    def start(cls, progress_id: str) -> "DownloadProgress":
        progress = cls(progress_id=progress_id)
        progress._persist()
        return progress

    def update(
        self,
        *,
        percent: float | None = None,
        status: str | None = None,
        error: str | None = None,
    ) -> None:
        if percent is not None:
            self.percent = percent
        if status is not None:
            self.status = status
        if error is not None:
            self.error = error
        self._persist()

    def _persist(self) -> None:
        payload = json.dumps({
            "percent": self.percent,
            "status": self.status,
            "error": self.error,
        })
        get_redis().set(
            ConfigManager().tubio.download_progress_redis_prefix + self.progress_id,
            payload,
            ex=ConfigManager().tubio.download_progress_ttl_s,
        )


def is_valid_progress_id(progress_id: str | None) -> bool:
    return bool(progress_id) and re.fullmatch(
        ConfigManager().tubio.download_progress_id_pattern, progress_id
    ) is not None


def get_download_progress(progress_id: str) -> DownloadProgress | None:
    raw = get_redis().get(
        ConfigManager().tubio.download_progress_redis_prefix + progress_id
    )
    if raw is None:
        return None
    data = json.loads(raw)
    return DownloadProgress(
        progress_id=progress_id,
        percent=data.get("percent", 0.0),
        status=data.get("status", "starting"),
        error=data.get("error"),
    )


def clear_download_progress(progress_id: str) -> None:
    get_redis().delete(
        ConfigManager().tubio.download_progress_redis_prefix + progress_id
    )


def _fetch(url: str, *, timeout: float, params: dict | None = None) -> requests.Response:
    try:
        response = requests.get(url, params=params, timeout=timeout)
        response.raise_for_status()
    except requests.RequestException as error:
        status = error.response.status_code if error.response is not None else None
        raise YouTubeRequestError(
            f"{type(error).__name__} (HTTP status {status})"
        ) from None
    return response


class AudioDownloader:
    @staticmethod
    def _base_ydl_opts(*, use_cookies: bool = True) -> dict:
        opts = {'quiet': True, 'no_warnings': True}
        cookie_path = ConfigManager().tubio.cookie_path
        if use_cookies and cookie_path.exists():
            opts['cookiefile'] = str(cookie_path)
        if ConfigManager().debug_mode:
            opts['nocheckcertificate'] = True
        return opts

    @staticmethod
    def extract_video_id(query: str) -> str | None:
        """Extract video ID from a YouTube URL. Returns None if not a valid YouTube URL."""
        query = query.strip()
        for pattern in ConfigManager().tubio.youtube_url_patterns:
            match = re.match(pattern, query)
            if match:
                return match.group(1)
        return None

    @staticmethod
    def get_video_info(
        video_id: str,
        cached_yt_vid_ids: set[str],
        *,
        max_duration: timedelta | None = None,
    ) -> dict | None:
        """Fetch video info, enforcing the supplied or standard duration limit."""
        url = ConfigManager().tubio.youtube_watch_url_template.format(
            video_id=video_id
        )
        ydl_opts = AudioDownloader._base_ydl_opts() | {'skip_download': True}

        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=False)
                if not info:
                    return None

                duration = info.get('duration', 0)
                vid_length = timedelta(seconds=duration)
                max_length = max_duration or ConfigManager().tubio.max_video_length

                if vid_length > max_length:
                    raise VideoTooLongError(video_id, vid_length, max_length)

                length_txt = AudioDownloader._format_duration(duration)

                cached = video_id in cached_yt_vid_ids
                view_count = info.get('view_count', 0)
                view_count_str = f"{view_count:,} views" if view_count else ''

                # Get best thumbnail URL
                thumbnail_url = info.get('thumbnail', '')
                if not thumbnail_url:
                    thumbnails = info.get('thumbnails', [])
                    if thumbnails:
                        # Prefer medium quality thumbnail
                        thumbnail_url = thumbnails[-1].get('url', '')

                return {
                    "video_id": video_id,
                    "url": url,
                    "title": info.get('title', ''),
                    "description": info.get('description', '')[:500] if info.get('description') else '',
                    "view_count": view_count_str,
                    "published": info.get('upload_date', ''),
                    "length": length_txt,
                    "cached": cached,
                    "thumbnail_url": thumbnail_url,
                }
        except VideoTooLongError:
            raise
        except Exception as error:
            log_event(
                "tubio", "tubio.video_info_failed",
                level=logging.ERROR, exc_info=error, error_type=type(error).__name__,
            )
            return None

    @staticmethod
    def _format_duration(seconds) -> str:
        """Format a duration in seconds as MM:SS or HH:MM:SS."""
        seconds = int(seconds or 0)
        hours, remainder = divmod(seconds, 3600)
        minutes, secs = divmod(remainder, 60)
        if hours > 0:
            return f"{hours}:{minutes:02d}:{secs:02d}"
        return f"{minutes}:{secs:02d}"

    @staticmethod
    def get_mix_related(video_id: str) -> list[dict]:
        """Fetch YouTube's Mix (radio) recommendations seeded by a video.

        Returns search-card-shaped dicts (same shape as search_youtube results).
        Best-effort: returns [] on failure so Surprise generation can exhaust
        cleanly instead of breaking the page.
        Each result carries an integer `duration_s` so the caller can apply the
        length cap.
        """
        cfg = ConfigManager().tubio
        log_event(
            "tubio", "tubio.youtube_mix_started",
            max_entries=cfg.surprise_mix_entries_per_seed,
        )
        url = cfg.youtube_mix_url_template.format(video_id=video_id)
        ydl_opts = AudioDownloader._base_ydl_opts() | {
            'skip_download': True,
            'extract_flat': True,
            'playlist_items': f"1-{cfg.surprise_mix_entries_per_seed}",
        }

        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=False)
            entries = (info or {}).get('entries') or []
        except Exception as error:
            log_event(
                "tubio", "tubio.youtube_mix_failed",
                level=logging.ERROR, exc_info=error, error_type=type(error).__name__,
            )
            return []

        results = []
        for entry in entries:
            if not entry:
                continue
            vid = entry.get('id')
            if not vid:
                continue
            duration = entry.get('duration') or 0
            thumbnails = entry.get('thumbnails') or []
            thumbnail_url = thumbnails[-1].get('url', '') if thumbnails else ''
            results.append({
                "video_id": vid,
                "url": cfg.youtube_watch_url_template.format(video_id=vid),
                "title": entry.get('title', ''),
                "description": entry.get('channel') or entry.get('uploader') or '',
                "view_count": '',
                "published": '',
                "length": AudioDownloader._format_duration(duration),
                "duration_s": int(duration),
                "cached": False,
                "thumbnail_url": thumbnail_url,
            })
        log_event(
            "tubio", "tubio.youtube_mix_completed",
            entries=len(entries), usable=len(results),
        )
        return results

    @staticmethod
    def get_vid_length(text: str) -> timedelta:
        parts = reversed(text.split(':'))
        sec_map = [ 1, 60, 3600 ]  # seconds, minutes, hours
        total_seconds = sum(int(part) * sec for part, sec in zip(parts, sec_map))

        return timedelta(seconds=total_seconds)

    @staticmethod
    def suggest_queries(query: str) -> list[str]:
        """Best-effort YouTube search-term suggestions for autocomplete.

        Uses Google's public suggest endpoint (returns JSON `[query, [suggestions...]]`).
        Never raises — returns [] on any network/parse failure so typing stays responsive.
        """
        cfg = ConfigManager().tubio
        try:
            response = _fetch(
                cfg.autocomplete_suggest_url,
                params={"client": "firefox", "ds": "yt", "q": query},
                timeout=cfg.autocomplete_request_timeout_s,
            )
            suggestions = json.loads(response.text)[1]
            return [str(s) for s in suggestions][: cfg.autocomplete_max_suggestions]
        except Exception as error:
            log_event(
                "tubio", "tubio.suggestions_failed",
                level=logging.WARNING, exc_info=error,
                error_type=type(error).__name__,
            )
            return []

    @staticmethod
    def _scrape_search_page(
        query: str,
        cached_yt_vid_ids: set[str],
        sp: str | None = None,
    ) -> dict:
        """Scrape a single YouTube results page, applying the max-length cap.

        Returns {"results": [survivors], "filtered_too_long": [long_video_ids], "raw_count": int}
        where raw_count is the number of parseable videoRenderer items on the page (before the
        length cap). `sp` is the raw base64 duration-filter param, added only when truthy.
        """
        params = {"search_query": query}
        if sp:
            params["sp"] = sp
        config = ConfigManager().tubio
        response = _fetch(
            config.youtube_search_url,
            params=params,
            timeout=config.youtube_search_request_timeout_s,
        )
        html = response.text
        # Extract ytInitialData JSON
        initial_data_match = re.search(r'var ytInitialData = (\{.*?\});', html, re.DOTALL)
        if not initial_data_match:
            log_event(
                "tubio", "tubio.search_scrape_failed",
                level=logging.WARNING, filter=sp,
                html_length=len(html), reason="initial_data_missing",
            )
            return {"results": [], "filtered_too_long": [], "raw_count": 0}
        try:
            data = json.loads(initial_data_match.group(1))
        except Exception as error:
            log_event(
                "tubio", "tubio.search_parse_failed",
                level=logging.WARNING, filter=sp, exc_info=error,
                error_type=type(error).__name__,
            )
            return {"results": [], "filtered_too_long": [], "raw_count": 0}
        # Traverse the JSON to get videoRenderer items
        sections = data.get('contents', {}) \
            .get('twoColumnSearchResultsRenderer', {}) \
            .get('primaryContents', {}) \
            .get('sectionListRenderer', {}) \
            .get('contents', [])

        results = []
        filtered_too_long = []
        raw_count = 0
        for section in sections:
            items = section.get('itemSectionRenderer', {}).get('contents', [])
            for item in items:
                video = item.get('videoRenderer')
                if not video:
                    continue
                length_txt = video.get('lengthText', {}).get('simpleText', '')
                if not length_txt:
                    continue
                raw_count += 1
                vid_id = video.get('videoId')
                vid_length = AudioDownloader.get_vid_length(length_txt)
                if vid_length > ConfigManager().tubio.max_video_length:
                    filtered_too_long.append(vid_id)
                    continue
                cached = vid_id in cached_yt_vid_ids

                view_count = video.get('viewCountText', {}).get('simpleText', '')
                published = video.get('publishedTimeText', {}).get('simpleText', '')
                title = ''.join([r.get('text', '') for r in video.get('title', {}).get('runs', [])])
                description = ''
                if 'detailedMetadataSnippets' in video:
                    description = ' '.join([s.get('snippetText', {}).get('runs', [{}])[0].get('text', '') for s in video['detailedMetadataSnippets']])

                # Get thumbnail URL (prefer medium quality)
                thumbnails = video.get('thumbnail', {}).get('thumbnails', [])
                thumbnail_url = thumbnails[-1].get('url', '') if thumbnails else ''

                results.append({
                    "video_id": vid_id,
                    "url": ConfigManager().tubio.youtube_watch_url_template.format(
                        video_id=vid_id
                    ),
                    "title": title,
                    "description": description,
                    "view_count": view_count,
                    "published": published,
                    "length": length_txt,
                    "cached": cached,
                    "thumbnail_url": thumbnail_url,
                })
        return {"results": results, "filtered_too_long": filtered_too_long, "raw_count": raw_count}

    @staticmethod
    def search_youtube(
        query: str,
        cached_yt_vid_ids: set[str],
        page: int = 0,
        *,
        direct_max_duration: timedelta | None = None,
    ) -> dict:
        """
        Search YouTube for videos matching the query. Returns a dict with paginated results
        and pagination metadata: {"results": [...], "page": int, "total_pages": int, ...}.
        If query is a direct YouTube URL, returns only that video with no pagination.

        Applies ordered length-filter fallback tiers (config.search_length_filter_sps): starts
        unfiltered, then falls back to short/medium duration buckets, accumulating deduped results
        until the requested page is filled or a tier returns nothing.

        Raises:
            VideoTooLongError: If a direct URL video exceeds its configured length limit.
        """
        # Check if query is a direct YouTube URL
        video_id = AudioDownloader.extract_video_id(query)
        if video_id:
            log_event(
                "tubio", "tubio.direct_video_lookup_started",
            )
            # Let VideoTooLongError propagate for direct URLs
            video_info = AudioDownloader.get_video_info(
                video_id,
                cached_yt_vid_ids,
                max_duration=direct_max_duration or ConfigManager().tubio.direct_video_max_length,
            )
            results = [video_info] if video_info else []
            return {"results": results, "page": 0, "total_pages": 1}

        cfg = ConfigManager().tubio
        page_size = cfg.max_results
        max_pages = cfg.max_search_pages

        # Search is stateless (each page click re-scrapes) and YouTube's duration
        # buckets are non-deterministic, so we always run every tier and build the
        # full deduped set. total_pages is then computed from what we actually have
        # — no speculative "next page" that could vanish on the follow-up request.
        combined = []
        seen = set()
        filtered_ids = set()
        tiers = cfg.search_length_filter_sps
        for tier_idx, sp in enumerate(tiers, start=1):
            log_event(
                "tubio", "tubio.search_tier_started",
                page=page, tier=tier_idx, tiers=len(tiers), filter=sp,
            )
            scraped = AudioDownloader._scrape_search_page(query, cached_yt_vid_ids, sp=sp)
            new_this_tier = 0
            for vid in scraped["results"]:
                if vid["video_id"] in seen:
                    continue
                seen.add(vid["video_id"])
                combined.append(vid)
                new_this_tier += 1
            filtered_ids.update(scraped["filtered_too_long"])
            log_event(
                "tubio", "tubio.search_tier_completed",
                tier=tier_idx, raw=scraped["raw_count"],
                survivors=len(scraped["results"]), new=new_this_tier,
                too_long=len(scraped["filtered_too_long"]),
                combined=len(combined),
            )

        tiers_tried = len(tiers)
        total_pages = min(max_pages, max(1, (len(combined) + page_size - 1) // page_size))
        page = max(0, min(page, total_pages - 1))
        start = page * page_size
        end = start + page_size
        filtered_too_long = len(filtered_ids - seen)
        log_event(
            "tubio", "tubio.search_source_completed",
            tiers_tried=tiers_tried, total_results=len(combined),
            page=page, total_pages=total_pages,
            returned=len(combined[start:end]),
            filtered_too_long=filtered_too_long,
        )
        return {
            "results": combined[start:end],
            "page": page,
            "total_pages": total_pages,
            "filtered_too_long": filtered_too_long,
            "max_video_length_minutes": int(cfg.max_video_length.total_seconds() // 60),
        }

    @staticmethod
    def download_thumbnail(
        video_id: str,
        crc: int,
        *,
        data: DataInterface | None = None,
    ) -> Path | None:
        """Download and cache the video thumbnail. Returns the local path or None on failure."""
        config = ConfigManager().tubio
        thumbnail_url = config.youtube_thumbnail_url_template.format(
            video_id=video_id
        )
        try:
            response = _fetch(
                thumbnail_url,
                timeout=config.youtube_thumbnail_request_timeout_s,
            )
            data = data or DataInterface()
            data.save_thumbnail(crc, response.content)
            log_event(
                "tubio", "tubio.thumbnail_cached",
                crc=crc,
            )
            return data.get_thumbnail_path(crc)
        except Exception as error:
            log_event(
                "tubio", "tubio.thumbnail_download_failed",
                level=logging.WARNING, crc=crc,
                exc_info=error, error_type=type(error).__name__,
            )
            return None

    @staticmethod
    def _build_ydl_opts(
        outtmpl: str,
        progress_hooks: list | None = None,
        max_duration: timedelta | None = None,
    ) -> dict:
        """Options for one audio download; live and over-long videos are skipped."""
        config = ConfigManager().tubio
        max_duration = max_duration or config.direct_video_max_length
        opts = AudioDownloader._base_ydl_opts(
            use_cookies=not ConfigManager().debug_mode
        ) | {
            'format': config.youtube_download_format,
            'outtmpl': outtmpl,
            'noplaylist': True,
            'match_filter': yt_dlp.utils.match_filter_func(
                f"!is_live & duration<={int(max_duration.total_seconds())}"
            ),
            'postprocessors': [{
                'key': 'FFmpegExtractAudio',
                'preferredcodec': config.youtube_audio_preferred_codec,
                'preferredquality': config.youtube_audio_preferred_quality,
            }],
        }
        if progress_hooks:
            opts['progress_hooks'] = progress_hooks
        if 'cookiefile' in opts:
            log_event("tubio", "tubio.cookie_file_enabled")
        return opts

    @staticmethod
    def download_audio_file(video_id: str, ydl_opts: dict) -> None:
        url = ConfigManager().tubio.youtube_watch_url_template.format(
            video_id=video_id
        )
        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                ydl.download([url])
        except yt_dlp.utils.DownloadError as e:
            fallback_client = ConfigManager().tubio.youtube_403_fallback_player_client
            if "HTTP Error 403" not in str(e) or not fallback_client:
                raise
            log_event(
                "tubio", "tubio.download_retry",
                level=logging.WARNING, reason="http_403", player_client=fallback_client,
            )
            retry_opts = {
                **ydl_opts,
                'extractor_args': {'youtube': {'player_client': [fallback_client]}},
            }
            with yt_dlp.YoutubeDL(retry_opts) as ydl:
                ydl.download([url])

    @staticmethod
    def _progress_hook(progress: DownloadProgress):
        def update(download: dict) -> None:
            if download['status'] == 'downloading':
                total = (
                    download.get('total_bytes')
                    or download.get('total_bytes_estimate', 0)
                )
                downloaded = download.get('downloaded_bytes', 0)
                percent = (downloaded / total) * 100 if total > 0 else None
                progress.update(status="downloading", percent=percent)
            elif download['status'] == 'finished':
                progress.update(status="processing", percent=100)
        return update

    @staticmethod
    def _download_to_temp(
        data: DataInterface,
        video_id: str,
        max_duration: timedelta,
        progress: DownloadProgress | None = None,
    ) -> Path:
        temp_template = data.find_avail_temp_file_path(ext=".%(ext)s")
        temp_template.parent.mkdir(parents=True, exist_ok=True)
        options = AudioDownloader._build_ydl_opts(
            temp_template.as_posix(),
            [AudioDownloader._progress_hook(progress)] if progress else None,
            max_duration,
        )
        AudioDownloader.download_audio_file(video_id, options)
        converted_file = temp_template.with_suffix('.m4a')
        if not converted_file.exists():
            # yt-dlp reports a video rejected by match_filter as a success.
            raise VideoNotAllowedError(max_duration)
        return converted_file

    @staticmethod
    def download_youtube_audio(
        video_id: str,
        title: str,
        user: User,
        crc: int | None = None,
        progress_id: str | None = None,
    ) -> AudioMetadata:
        """Download one video into the user's Favourites, or replace the audio of
        the existing track crc without changing playlists.

        progress_id publishes the download's progress.
        """
        replacing = crc is not None
        log_event(
            "tubio", "tubio.audio_download_started",
            user=user, requested_crc=crc,
        )
        data = DataInterface()
        progress = DownloadProgress.start(progress_id) if progress_id else None
        converted_file = None
        output_file = None
        metadata_saved = False
        try:
            converted_file = AudioDownloader._download_to_temp(
                data,
                video_id,
                ConfigManager().tubio.direct_video_limit(user.is_admin),
                progress,
            )
            if not replacing:
                crc = binascii.crc32(converted_file.read_bytes())
            audio = AudioMetadata(
                crc=crc,
                title=title,
                yt_video_id=video_id,
                is_cached=True,
                source_url=ConfigManager().tubio.youtube_watch_url_template.format(
                    video_id=video_id,
                ),
            )
            output_file = data.audio_file(crc)
            output_file.parent.mkdir(parents=True, exist_ok=True)
            converted_file.replace(output_file)
            with data.edit_metadata() as metadata:
                if not replacing:
                    metadata.get_user(user.id).add_to_playlist(crc)
                elif crc not in metadata.audios:
                    raise ValueError("Audio metadata was removed while downloading")
                metadata.audios[crc] = audio
            metadata_saved = True
            AudioDownloader.download_thumbnail(video_id, crc, data=data)
            if progress:
                progress.update(status="complete", percent=100)
        except Exception as error:
            if progress:
                # yt-dlp errors name the video, which Redis must not hold.
                progress.update(status="error", error="Download failed")
            if converted_file is not None:
                converted_file.unlink(missing_ok=True)
            if output_file is not None and not metadata_saved:
                output_file.unlink(missing_ok=True)
            log_event(
                "tubio", "tubio.audio_download_failed",
                level=logging.ERROR, user=user, exc_info=error, error_type=type(error).__name__,
            )
            raise

        log_event(
            "tubio", "tubio.audio_download_completed",
            user=user, crc=crc,
        )
        return audio

    @staticmethod
    def cache_youtube_audio(
        audio_metadata: AudioMetadata,
        *,
        max_duration: timedelta,
    ) -> None:
        """Materialize one uncached YouTube record without changing playlists."""
        video_id = audio_metadata.yt_video_id
        if not video_id:
            raise ValueError("Cannot cache audio without a YouTube video ID")

        log_event(
            "tubio", "tubio.lazy_download_started",
            crc=audio_metadata.crc,
        )
        data = DataInterface()
        converted = None
        output_file = None
        metadata_saved = False
        try:
            converted = AudioDownloader._download_to_temp(data, video_id, max_duration)
            output_file = data.audio_file(audio_metadata.crc)
            output_file.parent.mkdir(parents=True, exist_ok=True)
            converted.replace(output_file)
            with data.edit_metadata() as metadata:
                current = metadata.audios.get(audio_metadata.crc)
                if current is None:
                    raise ValueError("Audio metadata was removed while caching")
                current.is_cached = True
            metadata_saved = True
            AudioDownloader.download_thumbnail(
                video_id,
                audio_metadata.crc,
                data=data,
            )
            log_event(
                "tubio", "tubio.lazy_download_completed",
                crc=audio_metadata.crc, output=output_file.name,
            )
        except Exception as error:
            if converted is not None:
                converted.unlink(missing_ok=True)
            if output_file is not None and not metadata_saved:
                output_file.unlink(missing_ok=True)
            log_event(
                "tubio", "tubio.lazy_download_failed",
                level=logging.ERROR, crc=audio_metadata.crc,
                exc_info=error,
                error_type=type(error).__name__,
            )
            raise
