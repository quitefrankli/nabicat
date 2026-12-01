"""Loft maintenance jobs; registered in ``web_app.maintenance``."""

import logging
import tempfile
from pathlib import Path

from web_app.errors import APIError
from web_app.logging_utils import log_event
from web_app.loft.data_interface import DataInterface, PostType
from web_app.maintenance import MaintenanceReport


def _items_missing_thumbnails(di: DataInterface) -> list[tuple[str, str, str, str]]:
    """(project, post, filename, media type) for every gallery item without a thumbnail."""
    pending = []
    for project, project_store in di._read_meta_store().projects.items():
        for post, meta in project_store.posts.items():
            if meta.type != PostType.GALLERY or meta.template_data is None:
                continue
            for item in meta.template_data.items:
                if item.filename and not item.thumb:
                    pending.append((project, post, item.filename, item.type))
    return pending


def _backfill_item(di: DataInterface, project: str, post: str, filename: str, media_type: str) -> str:
    post_dir = di._post_dir(project, post)
    media_path = post_dir / filename
    if not media_path.is_file():
        raise FileNotFoundError(f"media file {filename} is missing")

    # Slow decoding/ffmpeg work happens before taking the metadata lock.
    with tempfile.TemporaryDirectory() as work_dir:
        duration = (
            di._probe_video_info(media_path, filename).duration
            if media_type == "video" else None
        )
        thumbnail = di._make_gallery_thumbnail(
            media_type, media_path, Path(work_dir), filename, duration,
        )

    thumb = di.gallery_thumb_relpath(filename)
    di.atomic_write(post_dir / thumb, data=thumbnail)
    with di.edit_meta() as store:
        meta = di._post_in_store(store, project, post)
        items = meta.template_data.items if meta and meta.template_data else []
        item = next((i for i in items if i.filename == filename), None)
        if item is None:
            di.atomic_delete(post_dir / thumb)
            return "item deleted meanwhile"
        item.thumb = thumb
    return f"created {thumb} ({len(thumbnail) // 1024} KiB)"


def backfill_gallery_thumbnails(dry_run: bool) -> MaintenanceReport:
    di = DataInterface()
    pending = _items_missing_thumbnails(di)
    report = MaintenanceReport(summary="")
    for project, post, filename, media_type in pending:
        label = f"{project}/{post}/{filename}"
        if dry_run:
            report.details.append(f"would create thumbnail for {label} ({media_type})")
            continue
        try:
            result = _backfill_item(di, project, post, filename, media_type)
        except (APIError, OSError) as error:
            report.failed += 1
            result = f"FAILED: {type(error).__name__}"
            log_event(
                "loft", "loft.thumbnail_backfill_failed",
                level=logging.WARNING, project=project, post=post,
                exc_info=error, error_type=type(error).__name__,
            )
        report.details.append(f"{label}: {result}")

    if dry_run:
        report.summary = f"{len(pending)} gallery item(s) without a thumbnail"
    else:
        report.summary = f"{len(pending) - report.failed} processed, {report.failed} failed"
    return report
