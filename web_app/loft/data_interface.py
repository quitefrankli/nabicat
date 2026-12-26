import html
import json
import logging
import os
import random
import re
import shutil
import tempfile
import time
import uuid
import zipfile
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import BinaryIO, Optional

from pydantic import BaseModel, ConfigDict, Field
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

from web_app.config import ConfigManager
from web_app.data_interface import DataInterface as BaseDataInterface
from web_app.errors import APIError
from web_app.image_processing import (
    identify_image_format,
    image_decoded_pixels,
    normalize_image_to_webp,
)
from web_app.loft.video_processing import GalleryVideoProcessor, VideoInfo
from web_app.redis_client import rmw_lock
from web_app.users import User
from web_app.logging_utils import log_event


_SLUG_RE = re.compile(r"[^a-z0-9]+")


class PostType(str, Enum):
    RAW = "raw"
    GALLERY = "gallery"


class PostVisibility(str, Enum):
    PUBLIC = "public"
    UNLISTED = "unlisted"
    RESTRICTED = "restricted"


class PostSummary(BaseModel):
    """What listings (contents card, topic pages, sitemap) need to know about a post."""

    project: str
    slug: str
    title: str
    date: str = ""
    cover: str | None = None


class Project(BaseModel):
    name: str
    posts: list[PostSummary]


class ScrapbookPiece(BaseModel):
    """One piece on a scrapbook page and the post it opens."""

    project: str
    post: str
    title: str
    # Post-relative picture path; None shows the piece as a handwritten note.
    image: str | None = None


class GalleryItem(BaseModel):
    type: str = "image"
    filename: str
    has_audio: bool | None = None
    # Post-relative path of the small preview WebP; None for items uploaded
    # before thumbnails existed, which fall back to the full media file.
    thumb: str | None = None


class GalleryTemplateData(BaseModel):
    description: str = ""
    items: list[GalleryItem] = Field(default_factory=list)


class Gallery(BaseModel):
    """View object returned by get_gallery — flattens title in alongside the
    gallery's description and items for templates/renderers."""

    title: str = ""
    description: str = ""
    items: list[GalleryItem] = Field(default_factory=list)


class PostMeta(BaseModel):
    """The persisted shape of a single post's metadata in meta.json.

    `template_data` round-trips to/from the on-disk "template-data" key via its
    alias; gallery posts populate it, other types leave it None.
    """

    model_config = ConfigDict(populate_by_name=True, extra="ignore", serialize_by_alias=True)

    type: PostType
    title: str = ""
    date: str = ""
    owner: str = ""
    visibility: PostVisibility = PostVisibility.PUBLIC
    # Post-relative path of a cover thumbnail; raw posts only (galleries use
    # their items' thumbnails).
    cover: str | None = None
    template_data: Optional[GalleryTemplateData] = Field(default=None, alias="template-data")

    def to_dict(self) -> dict:
        return self.model_dump(by_alias=True, exclude_none=True)


class PreparedGalleryUpload(BaseModel):
    media_type: str
    stem: str
    staged_path: Path
    staged_thumb_path: Path
    has_audio: bool | None = None


class StagedGallerySource(BaseModel):
    media_type: str
    stem: str
    display_name: str
    source_path: Path
    video_info: VideoInfo | None = None


class ProjectStore(BaseModel):
    posts: dict[str, PostMeta] = Field(default_factory=dict)


class MetaStore(BaseModel):
    """The persisted shape of the single global meta.json.

    `{"projects": {<project>: {"posts": {<post>: <PostMeta>}}}}`. Modeled so it
    can round-trip through edit_meta()/edit_model rather than raw-dict handling.
    """
    projects: dict[str, ProjectStore] = Field(default_factory=dict)


def make_raw_post(
    title: str,
    date: str,
    owner: str,
    visibility: PostVisibility = PostVisibility.PUBLIC,
    cover: str | None = None,
) -> PostMeta:
    return PostMeta(
        type=PostType.RAW,
        title=title,
        date=date,
        owner=owner,
        visibility=visibility,
        cover=cover,
    )


def make_gallery_post(title: str, date: str, owner: str, description: str = "") -> PostMeta:
    return PostMeta(
        type=PostType.GALLERY,
        title=title,
        date=date,
        owner=owner,
        template_data=GalleryTemplateData(description=description),
    )


def slugify(s: str) -> str:
    s = (s or "").strip().lower()
    s = _SLUG_RE.sub("-", s).strip("-")
    return s or "untitled"


class DataInterface(GalleryVideoProcessor, BaseDataInterface):
    def __init__(self):
        super().__init__()
        self._content_dir = ConfigManager().save_data_path / "loft"
        self.projects_dir = self._content_dir / "projects"
        self.projects_dir.mkdir(parents=True, exist_ok=True)

    # ---------- listing / reading ----------

    @staticmethod
    def _can_see_nonpublic_posts(user: Optional[User]) -> bool:
        if user is None or not getattr(user, "is_authenticated", False):
            return False
        return bool(user.has_elevated_access())

    def _post_visible_in_listing(self, meta: PostMeta, user: Optional[User]) -> bool:
        if meta.visibility == PostVisibility.PUBLIC:
            return True
        if meta.visibility == PostVisibility.UNLISTED:
            return bool(
                user is not None
                and getattr(user, "is_authenticated", False)
                and getattr(user, "is_admin", False)
            )
        return self._can_see_nonpublic_posts(user)

    def user_can_view(self, user: Optional[User], project: str, post: str) -> bool:
        if not self._is_post_address(project, post):
            return False
        meta = self.get_post_meta(project, post)
        return meta.visibility != PostVisibility.RESTRICTED or self._can_see_nonpublic_posts(user)

    @staticmethod
    def _post_summary(project: str, slug: str, meta: PostMeta) -> PostSummary:
        items = meta.template_data.items if meta.template_data else []
        return PostSummary(
            project=project,
            slug=slug,
            title=meta.title or slug,
            date=meta.date,
            cover=meta.cover or next(
                (i.thumb for i in items if i.thumb),
                next((i.filename for i in items if i.type == "image" and i.filename), None),
            ),
        )

    def get_posts_by_project(self, user: Optional[User] = None) -> list[Project]:
        store = self._read_meta_store()
        projects: list[Project] = []
        for project_dir in sorted(self.projects_dir.iterdir(), key=lambda p: p.name):
            if not project_dir.is_dir():
                continue
            project_store = store.projects.get(project_dir.name, ProjectStore())
            posts = []
            for post_dir in project_dir.iterdir():
                if not post_dir.is_dir():
                    continue
                # Post dirs without a meta record are listed as raw posts.
                meta = project_store.posts.get(post_dir.name) or PostMeta(type=PostType.RAW)
                if self._post_visible_in_listing(meta, user):
                    posts.append(self._post_summary(project_dir.name, post_dir.name, meta))
            posts.sort(key=lambda p: (p.date, p.slug), reverse=True)
            if posts:
                projects.append(Project(name=project_dir.name, posts=posts))
        # Posts are newest first; topics whose newest posts share a date stay alphabetical.
        projects.sort(key=lambda project: project.posts[0].date, reverse=True)
        return projects

    def get_home_collage(self, count: int) -> list[ScrapbookPiece]:
        """Random images from public gallery posts, one per post before any post repeats.

        Ignores the viewer on purpose: the front page shows the same kind of
        pictures to everyone. Videos are left out.
        """
        pools: list[tuple[str, str, str, list[str]]] = []
        for project, project_store in self._read_meta_store().projects.items():
            for slug, meta in project_store.posts.items():
                if meta.type != PostType.GALLERY or meta.visibility != PostVisibility.PUBLIC:
                    continue
                items = meta.template_data.items if meta.template_data else []
                # Thumbnail, else the full image for items uploaded before thumbnails.
                images = [item.thumb or item.filename for item in items if item.type == "image"]
                if images and self._post_dir(project, slug).is_dir():
                    random.shuffle(images)
                    pools.append((project, slug, meta.title or slug, images))
        random.shuffle(pools)

        pieces: list[ScrapbookPiece] = []
        for round_index in range(max((len(images) for *_, images in pools), default=0)):
            for project, slug, title, images in pools:
                if len(pieces) == count:
                    return pieces
                if round_index < len(images):
                    pieces.append(ScrapbookPiece(
                        project=project, post=slug, title=title, image=images[round_index],
                    ))
        return pieces

    def get_post_content(self, project: str, post: str) -> str:
        post_dir = self._post_dir(project, post)
        meta = self.get_post_meta(project, post)
        if meta.type == PostType.GALLERY:
            return self._render_gallery_index(meta, self.get_gallery(project, post))
        content_file = post_dir / "index.html"
        if not content_file.exists():
            raise FileNotFoundError(f"Content file not found for post {project}/{post}")
        return content_file.read_text(encoding="utf-8")

    def get_asset_path(self, project: str, post: str, filename: str) -> Path | None:
        post_dir = self._post_dir(project, post)
        asset_path = post_dir / filename
        # The route only checked visibility of this post, so the asset must stay inside it.
        if not asset_path.resolve().is_relative_to(post_dir.resolve()):
            return None
        return asset_path

    # ---------- meta ----------

    @staticmethod
    def _is_post_address(project: str, post: str) -> bool:
        """Whether both name exactly one directory level.

        "." or ".." would name another post's directory while missing its
        metadata, and posts without metadata count as public.
        """
        return all(
            part not in ("", ".", "..") and not any(char in part for char in "/\\\0")
            for part in (project, post)
        )

    def _post_dir(self, project: str, post: str) -> Path:
        path = self.projects_dir / project / post
        # The resolved path is checked too, so a symlink cannot lead outside projects_dir.
        if not self._is_post_address(project, post) or not path.resolve().is_relative_to(self.projects_dir.resolve()):
            raise APIError("Invalid path", reason="invalid_path")
        return path

    @property
    def meta_file(self) -> Path:
        return self._content_dir / "meta.json"

    def _read_meta_store(self) -> MetaStore:
        """Read-only load. For mutations use edit_meta() so the write is locked."""
        return self.load_model(self.meta_file, MetaStore) or MetaStore()

    def edit_meta(self):
        """Transactional edit of the shared meta.json.

        `with di.edit_meta() as store: store.projects[...]...` — locks the file,
        loads fresh, saves on clean exit (only if changed). The blob is global
        (all users/posts), so this is a global lock; keep slow work (transcodes)
        outside the block.
        """
        return self.edit_model(self.meta_file, MetaStore, exclude_none=True)

    def _post_entry(self, project: str, post: str) -> Optional[PostMeta]:
        project_store = self._read_meta_store().projects.get(project)
        if project_store is None:
            return None
        return project_store.posts.get(post)

    def get_post_meta(self, project: str, post: str) -> PostMeta:
        # Missing entries (e.g. a post dir with only index.html and no meta
        # record) fall back to a raw post so the index.html renderer is used.
        return self._post_entry(project, post) or PostMeta(type=PostType.RAW)

    def write_post_meta(self, project: str, post: str, meta: PostMeta) -> None:
        with self.edit_meta() as store:
            store.projects.setdefault(project, ProjectStore()).posts[post] = meta

    def _remove_post_meta(self, project: str, post: str) -> None:
        with self.edit_meta() as store:
            project_store = store.projects.get(project)
            if project_store is not None:
                project_store.posts.pop(post, None)
                if not project_store.posts:
                    store.projects.pop(project, None)

    @staticmethod
    def _post_in_store(store: MetaStore, project: str, post: str) -> Optional[PostMeta]:
        project_store = store.projects.get(project)
        return project_store.posts.get(post) if project_store else None

    def publish_raw_post(self, project: str, post: str, archive: BinaryIO, meta: PostMeta) -> PostMeta:
        """Unpack a zip into the post's directory, replacing any post already there.

        The archive is unpacked and checked in a staging directory, so a rejected
        upload changes nothing. Returns the saved metadata, including the cover.
        """
        post_dir = self._post_dir(project, post)
        cfg = ConfigManager().loft
        staging_root = self._content_dir / cfg.raw_post_staging_dirname
        self.ensure_private_directory(staging_root)
        self._cleanup_stale_staging(staging_root)
        with tempfile.TemporaryDirectory(dir=staging_root) as staging_dir_name:
            staged_dir = Path(staging_dir_name) / "post"
            staged_dir.mkdir()
            with zipfile.ZipFile(archive) as zip_file:
                for member in zip_file.namelist():
                    if not (staged_dir / member).resolve().is_relative_to(staged_dir.resolve()):
                        raise APIError("Zip contains path traversal", reason="archive_path_traversal")
                zip_file.extractall(staged_dir)
            if not (staged_dir / "index.html").is_file():
                raise APIError("Zip must contain index.html", reason="missing_index")
            # Old post folders carry their own metadata file; meta.json is shared now.
            self.atomic_delete(staged_dir / "meta.json")
            meta = meta.model_copy(update={"cover": self._make_raw_post_cover(staged_dir)})
            with rmw_lock(f"loft-raw-post:{project}/{post}"):
                self._swap_in_raw_post(project, post, post_dir, staged_dir, meta)
        return meta

    def _swap_in_raw_post(
        self, project: str, post: str, post_dir: Path, staged_dir: Path, meta: PostMeta,
    ) -> None:
        """Move a staged post into place, restricted until its files and metadata match."""
        previous_dir = staged_dir.with_name("previous")
        previous_meta = self._post_entry(project, post)
        self.write_post_meta(
            project, post, meta.model_copy(update={"visibility": PostVisibility.RESTRICTED}),
        )
        try:
            post_dir.parent.mkdir(exist_ok=True)
            if post_dir.exists():
                os.replace(post_dir, previous_dir)
            os.replace(staged_dir, post_dir)
        except OSError:
            if previous_dir.exists():
                os.replace(previous_dir, post_dir)
            if previous_meta is None:
                self._remove_post_meta(project, post)
            else:
                self.write_post_meta(project, post, previous_meta)
            raise
        self.write_post_meta(project, post, meta)

    def _make_raw_post_cover(self, post_dir: Path) -> str | None:
        """Thumbnail the raw post's optional cover image; return its post-relative path."""
        cfg = ConfigManager().loft
        source = next(
            (post_dir / name for name in cfg.raw_post_cover_filenames if (post_dir / name).is_file()),
            None,
        )
        if source is None:
            return None
        thumbnail = self._normalize_gallery_image(
            source, source.name, max_px=cfg.gallery_thumb_max_px, quality=cfg.gallery_thumb_quality,
        )
        cover = f"{cfg.gallery_thumb_dirname}/{source.name}.webp"
        self.atomic_write(post_dir / cover, data=thumbnail)
        return cover

    def user_can_edit(self, user: Optional[User], project: str, post: str) -> bool:
        if user is None or not getattr(user, "is_authenticated", False):
            return False
        if not self._is_post_address(project, post):
            return False
        owner = self.get_post_meta(project, post).owner
        if user.is_admin:
            return True
        return bool(owner) and owner == user.id

    # ---------- input validation ----------

    @staticmethod
    def _validate_text(value: str, field: str, max_chars: int) -> str:
        """Length-cap a user-supplied string and raise APIError if over budget."""
        if value is None:
            return ""
        if len(value) > max_chars:
            raise APIError(f"{field} is too long (max {max_chars} characters)", reason="text_too_long")
        return value

    # ---------- slug helpers ----------

    def reserve_post_slug(self, project_slug: str, title: str) -> str:
        """Return the slug for `title` under `project_slug`, or raise APIError
        if a post with the same slug already exists in that project."""
        slug = slugify(title)
        if (self.projects_dir / project_slug / slug).exists():
            raise APIError(
                f'A post titled "{title}" already exists in project '
                f'"{project_slug}". Pick a different title.',
                reason="post_already_exists",
            )
        return slug

    # ---------- quota ----------

    @staticmethod
    def _dir_size(path: Path) -> int:
        total = 0
        for p in path.rglob("*"):
            if p.is_file():
                try:
                    total += p.stat().st_size
                except OSError:
                    pass
        return total

    def user_storage_bytes(self, username: str) -> int:
        total = 0
        for project_dir in self.projects_dir.iterdir():
            if not project_dir.is_dir():
                continue
            for post_dir in project_dir.iterdir():
                if not post_dir.is_dir():
                    continue
                meta = self.get_post_meta(project_dir.name, post_dir.name)
                if meta.owner == username:
                    total += self._dir_size(post_dir)
        return total

    def quota_bytes(self, user: User) -> int:
        cfg = ConfigManager()
        return cfg.loft.admin_quota_bytes if user.has_elevated_access() else cfg.loft.non_admin_quota_bytes

    def check_quota(self, user: User, additional_bytes: int) -> None:
        used = self.user_storage_bytes(user.id)
        limit = self.quota_bytes(user)
        if used + additional_bytes > limit:
            raise APIError(
                f"Storage quota exceeded ({used + additional_bytes} > {limit} bytes). "
                f"Free up space by deleting existing posts.",
                reason="storage_quota_exceeded",
            )

    # ---------- gallery ----------

    def create_gallery_post(self, user: User, project_input: str, title: str, description: str) -> tuple[str, str]:
        cfg = ConfigManager()
        self._validate_text(project_input, "Topic name", cfg.loft.project_slug_max_chars)
        title = self._validate_text(title, "Title", cfg.loft.title_max_chars)
        description = self._validate_text(description, "Description", cfg.loft.description_max_chars)
        project_slug = slugify(project_input)
        if not title.strip():
            raise APIError("Title is required", reason="title_required")
        post_slug = self.reserve_post_slug(project_slug, title)
        post_dir = self.projects_dir / project_slug / post_slug
        post_dir.mkdir(parents=True, exist_ok=True)
        post_meta = make_gallery_post(
            title.strip(),
            datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"),
            user.id,
            description,
        )
        self.write_post_meta(project_slug, post_slug, post_meta)
        return project_slug, post_slug

    def get_gallery(self, project: str, post: str) -> Gallery:
        meta = self.get_post_meta(project, post)
        if meta.type != PostType.GALLERY:
            return Gallery()
        td = meta.template_data or GalleryTemplateData()
        return Gallery(
            title=meta.title,
            description=td.description,
            items=[item for item in td.items if item.filename],
        )

    def update_gallery_meta(
        self,
        project: str,
        post: str,
        title: str,
        description: str,
        media_order: list[str] | None = None,
    ) -> None:
        cfg = ConfigManager()
        title = self._validate_text(title, "Title", cfg.loft.title_max_chars)
        description = self._validate_text(description, "Description", cfg.loft.description_max_chars)
        with self.edit_meta() as store:
            meta = self._post_in_store(store, project, post)
            if meta is None or meta.type != PostType.GALLERY:
                raise APIError("Post is not a gallery post", reason="post_is_not_a_gallery_post")
            if not title.strip():
                raise APIError("Title is required", reason="title_required")
            meta.title = title.strip()
            td = meta.template_data or GalleryTemplateData()
            td.description = description
            if media_order is not None:
                current = [item for item in td.items if item.filename]
                by_filename = {item.filename: item for item in current}
                if (
                    len(by_filename) != len(current)
                    or len(media_order) != len(current)
                    or len(set(media_order)) != len(media_order)
                    or set(media_order) != set(by_filename)
                ):
                    raise APIError("Media order does not match the current gallery", reason="media_order_does_not_match_the_current_gallery")
                td.items = [by_filename[filename] for filename in media_order]
            meta.template_data = td

    def add_gallery_media(self, user: User, project: str, post: str, files: list[FileStorage]) -> int:
        post_dir = self._post_dir(project, post)
        meta = self._post_entry(project, post)
        if meta is None or meta.type != PostType.GALLERY:
            raise APIError("Post is not a gallery post", reason="post_is_not_a_gallery_post")

        cfg = ConfigManager().loft
        uploads = [file for file in files if file and file.filename]
        if len(uploads) > cfg.gallery_max_files_per_upload:
            raise APIError(
                f"Too many media files "
                f"(max {cfg.gallery_max_files_per_upload} per upload)",
                reason="too_many_media_files",
            )
        if not uploads:
            return 0

        staging_root = (
            cfg.gallery_staging_root
            or ConfigManager().temp_dir / cfg.gallery_staging_dirname
        )
        try:
            staging_root.mkdir(
                mode=cfg.gallery_staging_dir_mode,
                parents=True,
                exist_ok=True,
            )
            if staging_root.is_symlink() or not staging_root.is_dir():
                raise APIError("Gallery upload staging path is unsafe", reason="gallery_upload_staging_path_is_unsafe")
        except OSError as error:
            raise APIError(
                "Could not prepare gallery upload staging",
                reason="could_not_prepare_gallery_upload_staging",
            ) from error
        self._cleanup_stale_staging(staging_root)
        with tempfile.TemporaryDirectory(dir=staging_root) as staging_dir_name:
            staging_dir = Path(staging_dir_name)
            prepared = self._prepare_gallery_uploads(uploads, staging_dir)
            if not prepared:
                return 0

            total_final_bytes = sum(
                item.staged_path.stat().st_size + item.staged_thumb_path.stat().st_size
                for item in prepared
            )
            storage_owner_id = meta.owner or user.id
            quota_user = self._quota_user_for_storage_owner(
                user,
                storage_owner_id,
            )
            # Serialize the short quota-check/finalize span per storage owner. Slow
            # decoding and transcoding has already completed outside this lock.
            try:
                with rmw_lock(
                    f"loft-quota:{storage_owner_id}",
                    timeout_s=cfg.gallery_quota_lock_timeout_s,
                    blocking_timeout_s=(
                        cfg.gallery_quota_lock_blocking_timeout_s
                    ),
                ):
                    self._recover_gallery_publish_journals(storage_owner_id)
                    self.check_quota(quota_user, total_final_bytes)
                    return self._publish_gallery_uploads(
                        project,
                        post,
                        post_dir,
                        prepared,
                        storage_owner_id,
                    )
            except TimeoutError as error:
                raise APIError(
                    "Gallery upload finalization is busy; try again",
                    reason="gallery_upload_finalization_is_busy_try_again",
                ) from error

    @staticmethod
    def _quota_user_for_storage_owner(
        acting_user: User,
        storage_owner_id: str,
    ) -> User:
        if storage_owner_id == acting_user.id:
            return acting_user
        try:
            owner = BaseDataInterface().load_users().get(storage_owner_id)
        except (OSError, ValueError) as error:
            log_event(
                "loft", "loft.gallery_owner_load_failed",
                level=logging.WARNING, user=storage_owner_id,
                exc_info=error, error_type=type(error).__name__,
            )
            owner = None
        # Falling back to non-elevated is conservative when an old post refers
        # to a user that no longer exists.
        return owner or User(storage_owner_id)

    @staticmethod
    def _cleanup_stale_staging(staging_root: Path) -> None:
        cutoff = time.time() - ConfigManager().loft.gallery_staging_max_age_s
        for entry in staging_root.iterdir():
            try:
                if entry.stat().st_mtime >= cutoff:
                    continue
                if entry.is_dir():
                    shutil.rmtree(entry)
                else:
                    entry.unlink()
            except FileNotFoundError:
                # Another worker may clean the same abandoned entry.
                continue
            except OSError as error:
                log_event(
                    "loft", "loft.staging_cleanup_failed",
                    level=logging.WARNING, path=entry.name,
                    exc_info=error, error_type=type(error).__name__,
                )

    def _prepare_gallery_uploads(
        self,
        files: list[FileStorage],
        staging_dir: Path,
    ) -> list[PreparedGalleryUpload]:
        cfg = ConfigManager().loft
        staged_sources: list[StagedGallerySource] = []
        total_source_bytes = 0
        total_image_pixels = 0
        video_count = 0
        max_file_bytes = max(
            cfg.gallery_image_max_upload_bytes,
            cfg.gallery_video_max_upload_bytes,
        )

        for index, upload in enumerate(files):
            safe_name = secure_filename(upload.filename or "")
            display_name = safe_name or "upload"
            stem = (Path(display_name).stem or "upload")[
                :cfg.gallery_media_filename_max_chars
            ].rstrip(". ")
            stem = stem or "upload"
            source_path = staging_dir / f"{index}.source"
            source_bytes = self._spool_gallery_upload(
                upload,
                source_path,
                max_file_bytes=max_file_bytes,
                total_so_far=total_source_bytes,
            )
            total_source_bytes += source_bytes
            if source_bytes == 0:
                continue

            image_format = identify_image_format(source_path)
            if image_format is not None:
                if image_format not in cfg.gallery_image_allowed_formats:
                    raise APIError(
                        f"Unsupported image format for {display_name}: "
                        f"{image_format}",
                        reason="unsupported_image_format_for",
                    )
                if source_bytes > cfg.gallery_image_max_upload_bytes:
                    raise APIError(f"Image {display_name} is too large", reason="image_is_too_large")
                total_image_pixels += image_decoded_pixels(source_path)
                if (
                    total_image_pixels
                    > cfg.gallery_image_max_batch_pixels
                ):
                    raise APIError(
                        "Selected images exceed the decoded pixel budget",
                        reason="selected_images_exceed_the_decoded_pixel_budget",
                    )
                staged_sources.append(
                    StagedGallerySource(
                        media_type="image",
                        stem=stem,
                        display_name=display_name,
                        source_path=source_path,
                    )
                )
                continue

            if source_bytes > cfg.gallery_video_max_upload_bytes:
                raise APIError(f"Video {display_name} is too large", reason="video_is_too_large")
            try:
                source_info = self._validate_video(source_path, display_name)
            except APIError as error:
                if str(error) in {
                    f"Could not process {display_name} as a video",
                    f"Unsupported video container for {display_name}",
                }:
                    raise APIError(
                        f"Unsupported or invalid media: {display_name}",
                        reason="unsupported_or_invalid_media",
                    ) from error
                raise
            video_count += 1
            if video_count > cfg.gallery_max_videos_per_upload:
                raise APIError(
                    "Too many videos "
                    f"(max {cfg.gallery_max_videos_per_upload} per upload)",
                    reason="too_many_videos",
                )
            staged_sources.append(
                StagedGallerySource(
                    media_type="video",
                    stem=stem,
                    display_name=display_name,
                    source_path=source_path,
                    video_info=source_info,
                )
            )

        prepared: list[PreparedGalleryUpload] = []
        for index, source in enumerate(staged_sources):
            if source.media_type == "image":
                image_data = self._normalize_gallery_image(
                    source.source_path,
                    source.display_name,
                    max_px=cfg.gallery_display_max_px,
                    quality=cfg.gallery_display_quality,
                )
                output_path = staging_dir / f"normalized-{index}.webp"
                self.atomic_write(output_path, data=image_data)
                thumb_path = staging_dir / f"thumb-{index}.webp"
                self.atomic_write(
                    thumb_path,
                    data=self._make_gallery_thumbnail(
                        "image", output_path, staging_dir, source.display_name, None,
                    ),
                )
                prepared.append(
                    PreparedGalleryUpload(
                        media_type="image",
                        stem=source.stem,
                        staged_path=output_path,
                        staged_thumb_path=thumb_path,
                    )
                )
                continue

            source_info = source.video_info
            if source_info is None:
                raise APIError(
                    f"Could not process {source.display_name} as a video",
                    reason="could_not_process_as_a_video",
                )
            output_path = staging_dir / f"normalized-{index}.mp4"
            self._transcode_video(
                source.source_path,
                output_path,
                source.display_name,
                source_info,
            )
            output_info = self._validate_normalized_video(
                output_path,
                source.display_name,
            )
            if (
                output_info.duration is None
                or source_info.duration is None
                or output_info.duration
                + cfg.gallery_video_duration_tolerance_s
                < source_info.duration
            ):
                raise APIError(
                    f"Normalized video {source.display_name} is incomplete",
                    reason="normalized_video_is_incomplete",
                )
            thumb_path = staging_dir / f"thumb-{index}.webp"
            self.atomic_write(
                thumb_path,
                data=self._make_gallery_thumbnail(
                    "video", output_path, staging_dir, source.display_name, output_info.duration,
                ),
            )
            prepared.append(
                PreparedGalleryUpload(
                    media_type="video",
                    stem=source.stem,
                    staged_path=output_path,
                    staged_thumb_path=thumb_path,
                    has_audio=output_info.audio_index is not None,
                )
            )

        return prepared

    @staticmethod
    def _spool_gallery_upload(
        upload: FileStorage,
        destination: Path,
        *,
        max_file_bytes: int,
        total_so_far: int,
    ) -> int:
        cfg = ConfigManager().loft
        written = 0
        with destination.open("wb") as output:
            while True:
                chunk = upload.read(cfg.gallery_upload_stream_chunk_bytes)
                if not chunk:
                    break
                written += len(chunk)
                if written > max_file_bytes:
                    raise APIError(f"Media file {upload.filename} is too large", reason="media_file_is_too_large")
                if total_so_far + written > cfg.gallery_upload_max_total_bytes:
                    raise APIError(
                        "Selected media exceeds the total upload size limit",
                        reason="selected_media_exceeds_the_total_upload_size_limit",
                    )
                output.write(chunk)
        return written

    def _publish_gallery_uploads(
        self,
        project: str,
        post: str,
        post_dir: Path,
        prepared: list[PreparedGalleryUpload],
        storage_owner_id: str,
    ) -> int:
        moved_paths: list[Path] = []
        journal_path: Path | None = None
        try:
            with self.edit_meta() as store:
                meta = self._post_in_store(store, project, post)
                if (
                    meta is None
                    or meta.type != PostType.GALLERY
                    or (meta.owner or storage_owner_id) != storage_owner_id
                    or not post_dir.is_dir()
                ):
                    raise APIError("Post is not a gallery post", reason="post_is_not_a_gallery_post")

                td = meta.template_data or GalleryTemplateData()
                existing_names = {
                    item.filename for item in td.items if item.filename
                }
                added: list[GalleryItem] = []
                destinations: list[tuple[PreparedGalleryUpload, str, Path]] = []
                for item in prepared:
                    extension = ".webp" if item.media_type == "image" else ".mp4"
                    filename = f"{item.stem}{extension}"
                    suffix = 2
                    while (
                        filename in existing_names
                        or (post_dir / filename).exists()
                    ):
                        filename = f"{item.stem}-{suffix}{extension}"
                        suffix += 1

                    destination = post_dir / filename
                    destinations.append((item, filename, destination))
                    existing_names.add(filename)

                cfg = ConfigManager().loft
                journal_path = post_dir / (
                    f"{cfg.gallery_publish_journal_prefix}"
                    f"{uuid.uuid4().hex}"
                    f"{cfg.gallery_publish_journal_suffix}"
                )
                self.atomic_write(
                    journal_path,
                    data=json.dumps(
                        {
                            "filenames": [
                                filename
                                for _, filename, _ in destinations
                            ]
                        }
                    ),
                    encoding="utf-8",
                )

                for item, filename, destination in destinations:
                    thumb = self.gallery_thumb_relpath(filename)
                    thumb_destination = post_dir / thumb
                    self.ensure_private_directory(thumb_destination.parent)
                    for staged, final in (
                        (item.staged_path, destination),
                        (item.staged_thumb_path, thumb_destination),
                    ):
                        os.replace(staged, final)
                        moved_paths.append(final)
                        final.chmod(ConfigManager().app_data_file_mode)
                    added.append(
                        GalleryItem(
                            type=item.media_type,
                            filename=filename,
                            has_audio=(
                                item.has_audio
                                if item.media_type == "video"
                                else None
                            ),
                            thumb=thumb,
                        )
                    )

                td.items = [
                    item for item in td.items if item.filename
                ] + added
                meta.template_data = td
        except Exception as error:
            rollback_failed = False
            for moved_path in moved_paths:
                try:
                    self.atomic_delete(moved_path)
                except OSError as rollback_error:
                    rollback_failed = True
                    log_event(
                        "loft", "loft.gallery_rollback_failed",
                        level=logging.ERROR, path=moved_path.name,
                        exc_info=rollback_error,
                        error_type=type(rollback_error).__name__,
                    )
            if journal_path is not None and not rollback_failed:
                try:
                    self.atomic_delete(journal_path)
                except OSError as cleanup_error:
                    log_event(
                        "loft", "loft.gallery_journal_cleanup_failed",
                        level=logging.WARNING, path=journal_path.name,
                        exc_info=cleanup_error,
                        error_type=type(cleanup_error).__name__,
                    )
            if isinstance(error, OSError):
                raise APIError(
                    "Could not finalize gallery upload",
                    reason="could_not_finalize_gallery_upload",
                ) from error
            raise

        if journal_path is not None:
            try:
                self.atomic_delete(journal_path)
            except OSError as error:
                # The committed metadata is authoritative. A later upload will
                # see that the journal's filenames are referenced and remove it.
                log_event(
                    "loft", "loft.gallery_journal_cleanup_failed",
                    level=logging.WARNING, path=journal_path.name,
                    committed=True, exc_info=error,
                    error_type=type(error).__name__,
                )

        return len(prepared)

    def _recover_gallery_publish_journals(
        self,
        storage_owner_id: str,
    ) -> None:
        cfg = ConfigManager().loft
        journal_pattern = (
            f"{cfg.gallery_publish_journal_prefix}"
            f"*{cfg.gallery_publish_journal_suffix}"
        )
        with self.edit_meta() as store:
            for project, project_store in store.projects.items():
                for post, meta in project_store.posts.items():
                    if (
                        meta.type != PostType.GALLERY
                        or (meta.owner or storage_owner_id)
                        != storage_owner_id
                    ):
                        continue
                    post_dir = self._post_dir(project, post)
                    if not post_dir.is_dir():
                        continue
                    referenced = {
                        item.filename
                        for item in (
                            meta.template_data or GalleryTemplateData()
                        ).items
                        if item.filename
                    }
                    for journal_path in post_dir.glob(journal_pattern):
                        try:
                            payload = json.loads(
                                journal_path.read_text(encoding="utf-8")
                            )
                            filenames = payload.get("filenames", [])
                            if not isinstance(filenames, list):
                                filenames = []
                            for filename in filenames:
                                if (
                                    not isinstance(filename, str)
                                    or Path(filename).name != filename
                                    or filename in referenced
                                ):
                                    continue
                                self.atomic_delete(post_dir / filename)
                                self.atomic_delete(
                                    post_dir / self.gallery_thumb_relpath(filename)
                                )
                            self.atomic_delete(journal_path)
                        except (OSError, ValueError, TypeError) as error:
                            log_event(
                                "loft", "loft.gallery_journal_recovery_failed",
                                level=logging.WARNING, path=journal_path.name,
                                exc_info=error, error_type=type(error).__name__,
                            )

    def delete_gallery_media(self, project: str, post: str, filename: str) -> None:
        post_dir = self._post_dir(project, post)
        with self.edit_meta() as store:
            meta = self._post_in_store(store, project, post)
            if meta is None or meta.type != PostType.GALLERY:
                raise APIError("Post is not a gallery post", reason="post_is_not_a_gallery_post")
            td = meta.template_data or GalleryTemplateData()
            item = next((item for item in td.items if item.filename == filename), None)
            if item is None:
                raise APIError("Media not found in gallery", reason="media_not_found_in_gallery")
            self.atomic_delete(post_dir / filename)
            if item.thumb:
                self.atomic_delete(post_dir / item.thumb)
            td.items = [item for item in td.items if item.filename != filename]
            meta.template_data = td

    # ---------- thumbnails / video processing ----------

    def _normalize_gallery_image(
        self,
        source: Path,
        display_name: str,
        *,
        max_px: int,
        quality: int,
    ) -> bytes:
        try:
            return normalize_image_to_webp(
                source,
                max_px=max_px,
                quality=quality,
                max_pixels=ConfigManager().loft.max_image_pixels,
            )
        except APIError as error:
            log_event(
                "loft", "loft.image_normalization_failed",
                level=logging.WARNING, filename=display_name,
                reason="normalization_error",
                error_type=type(error).__name__,
            )
            if "pixel limit" in str(error):
                raise APIError(
                    f"Image {display_name} is too large to process",
                    reason="image_is_too_large_to_process",
                ) from error
            raise APIError(
                f"Could not process {display_name} as an image",
                reason="could_not_process_as_an_image",
            ) from error

    @staticmethod
    def gallery_thumb_relpath(filename: str) -> str:
        """Post-relative thumbnail path; keyed by the full filename so an image
        and a video sharing a stem never collide."""
        return f"{ConfigManager().loft.gallery_thumb_dirname}/{filename}.webp"

    def _make_gallery_thumbnail(
        self,
        media_type: str,
        media_path: Path,
        work_dir: Path,
        display_name: str,
        video_duration: float | None,
    ) -> bytes:
        """Return thumbnail WebP bytes for a normalized gallery image or video."""
        cfg = ConfigManager().loft
        source = media_path
        if media_type == "video":
            source = work_dir / f"{media_path.stem}-poster.png"
            self._extract_poster_frame(media_path, source, display_name, video_duration)
        return self._normalize_gallery_image(
            source,
            display_name,
            max_px=cfg.gallery_thumb_max_px,
            quality=cfg.gallery_thumb_quality,
        )

    # ---------- delete post ----------

    def delete_post(self, project: str, post: str) -> None:
        post_dir = self._post_dir(project, post)
        if not post_dir.exists():
            return
        shutil.rmtree(post_dir)
        self._remove_post_meta(project, post)
        project_dir = post_dir.parent
        if project_dir.is_dir() and not any(project_dir.iterdir()):
            project_dir.rmdir()

    # ---------- rendering ----------

    def _render_gallery_index(self, meta: PostMeta, gallery: Gallery) -> str:
        cfg = ConfigManager()
        title = html.escape(gallery.title or meta.title)
        description = html.escape(gallery.description)
        media_html = []
        for item in gallery.items:
            if not item.filename:
                continue
            name = html.escape(item.filename)
            thumb = html.escape(item.thumb) if item.thumb else None
            if item.type == "video":
                sound_control = ""
                if item.has_audio:
                    sound_control = (
                        f'<button type="button" class="loft-video-sound" '
                        f'data-video-sound aria-label="Unmute video" aria-pressed="false">'
                        f'<i class="bi bi-volume-mute-fill" aria-hidden="true"></i>'
                        f'</button>'
                    )
                poster = f'poster="{thumb}" ' if thumb else ""
                media_html.append(
                    f'<figure class="loft-gallery-photo loft-gallery-video">'
                    f'<video data-loft-video {poster}'
                    f'autoplay loop muted playsinline preload="metadata">'
                    f'<source src="{name}" type="video/mp4">'
                    f'</video>'
                    f'{sound_control}'
                    f'</figure>'
                )
            else:
                media_html.append(
                    f'<figure class="loft-gallery-photo">'
                    f'<button type="button" class="loft-gallery-photo-btn" data-full="{name}">'
                    f'<img loading="lazy" decoding="async" '
                    f'src="data:image/gif;base64,R0lGODlhAQABAAAAACwAAAAAAQABAAA=" '
                    f'data-gallery-src="{thumb or name}" alt="">'
                    f'</button>'
                    f'</figure>'
                )
        feed = "\n".join(media_html) if media_html else (
            '<p class="loft-gallery-empty">No media yet.</p>'
        )
        desc_block = f'<p class="loft-gallery-desc">{description}</p>' if description else ""
        return (
            f'<article class="loft-post loft-gallery" data-gallery-loader '
            f'data-gallery-concurrency="{cfg.loft.gallery_image_concurrency}" '
            f'data-gallery-stagger-ms="{cfg.loft.gallery_image_stagger_ms}" '
            f'data-gallery-max-retries="{cfg.loft.gallery_image_max_retries}" '
            f'data-gallery-retry-delay-ms="{cfg.loft.gallery_image_retry_delay_ms}">'
            f'<header class="loft-post-header">'
            f'<h1>{title}</h1>'
            f'{self._render_byline(meta)}'
            f'{desc_block}'
            f'</header>'
            f'<div class="loft-gallery-feed">{feed}</div>'
            f'</article>'
        )

    @staticmethod
    def _render_byline(meta: PostMeta) -> str:
        date = html.escape(meta.date[:10])
        owner = html.escape(meta.owner)
        if owner and date:
            inner = f'by <span class="loft-post-author">{owner}</span> &middot; {date}'
        elif owner:
            inner = f'by <span class="loft-post-author">{owner}</span>'
        elif date:
            inner = date
        else:
            return ""
        return f'<p class="loft-post-meta">{inner}</p>'

    # ---------- base hooks ----------

    def delete_user_data(self, user: User) -> None:
        with self.edit_meta() as store:
            for project, project_store in list(store.projects.items()):
                for post, meta in list(project_store.posts.items()):
                    if meta.owner == user.id:
                        shutil.rmtree(self._post_dir(project, post), ignore_errors=True)
                        project_store.posts.pop(post, None)
                if not project_store.posts:
                    store.projects.pop(project, None)
                    project_dir = self.projects_dir / project
                    if project_dir.is_dir() and not any(project_dir.iterdir()):
                        project_dir.rmdir()

    def backup_data(self, backup_dir: Path) -> None:
        if self._content_dir.exists():
            self._backup_subtree(
                self._content_dir, backup_dir, "loft",
                ignore=shutil.ignore_patterns(
                    *ConfigManager().loft.gallery_backup_excluded_names
                ),
            )
