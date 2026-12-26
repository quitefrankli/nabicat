"""Images that forms attach to goals and progress logs."""

import io

from flask import request

from web_app.config import ConfigManager
from web_app.image_processing import ImageProcessingError, normalize_image_to_webp
from web_app.todoist.data_interface import DataInterface
from web_app.todoist.errors import TodoistRejection
from web_app.users import User


def _reject(message: str, reason: str, status: int = 400) -> TodoistRejection:
    return TodoistRejection(message, event="todoist.image_upload_rejected", reason=reason, status=status)


def read_uploaded_images(di: DataInterface, user: User) -> list[bytes]:
    """The request's images as metadata-free WebP, or a TodoistRejection if any is not acceptable.

    Decoding is slow, so call this before taking the goals lock.
    """
    config = ConfigManager().todoist
    uploads = [upload for upload in request.files.getlist("images") if upload.filename]
    if not uploads:
        return []
    if len(uploads) > config.images_per_request:
        raise _reject(f"Attach at most {config.images_per_request} images at a time", "too_many_images")
    try:
        images = [
            normalize_image_to_webp(
                io.BytesIO(upload.stream.read()),
                max_px=config.image_max_px,
                quality=config.image_quality,
                max_pixels=config.image_max_pixels,
                formats=config.image_formats,
            )
            for upload in uploads
        ]
    except ImageProcessingError as error:
        raise _reject(
            "One of the images could not be used. Attach PNG, JPEG or WebP images of an ordinary size.",
            error.reason,
        ) from error
    if di.images_size(user) + sum(map(len, images)) > config.user_images_max_bytes:
        limit_mb = config.user_images_max_bytes // (1024 * 1024)
        raise _reject(f"Your goals can hold {limit_mb} MB of images. Remove some first.", "image_storage_full", 413)
    return images
