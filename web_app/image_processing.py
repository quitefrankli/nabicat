"""Content-driven image normalization for uploaded images."""

from io import BytesIO
from pathlib import Path
from typing import BinaryIO

from PIL import Image, ImageOps, UnidentifiedImageError

from web_app.config import ConfigManager
from web_app.errors import APIError

try:
    from pillow_heif import register_heif_opener
except ImportError:  # The dependency may be absent in an unprovisioned dev env.
    register_heif_opener = None
else:
    register_heif_opener()


# Set once per process; never change Pillow's global limit around individual requests.
# Keep its warning threshold aligned with the explicit pre-decode Loft limit.
Image.MAX_IMAGE_PIXELS = ConfigManager().loft.max_image_pixels


class ImageProcessingError(APIError):
    """Raised when an upload cannot be safely normalized as an image."""


def identify_image_format(source: Path) -> str | None:
    """Return Pillow's content-derived format name, or ``None`` if not an image."""

    try:
        with Image.open(source) as image:
            return image.format.upper() if image.format else None
    except (
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
        UnidentifiedImageError,
        OSError,
        SyntaxError,
        ValueError,
    ):
        return None


def image_decoded_pixels(source: Path) -> int:
    """Return decoded canvas pixels without loading the full raster."""

    try:
        with Image.open(source) as image:
            width, height = image.size
            return width * height
    except (
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
        UnidentifiedImageError,
        OSError,
        SyntaxError,
        ValueError,
    ) as error:
        raise ImageProcessingError(
            f"Could not inspect {source.name} as an image",
            reason="could_not_inspect_as_an_image",
        ) from error


def _has_alpha(image: Image.Image) -> bool:
    return "A" in image.getbands() or "transparency" in image.info


def _convert_to_srgb(image: Image.Image) -> Image.Image:
    has_alpha = _has_alpha(image)
    if image.mode == "P" and "transparency" in image.info:
        image = image.copy()
        image.apply_transparency()
    alpha = image.convert("RGBA").getchannel("A") if has_alpha else None
    colour = image.convert("RGB")
    icc_profile = image.info.get("icc_profile")

    if icc_profile:
        try:
            from PIL import ImageCms

            source_profile = ImageCms.ImageCmsProfile(BytesIO(icc_profile))
            srgb_profile = ImageCms.createProfile("sRGB")
            colour = ImageCms.profileToProfile(
                colour,
                source_profile,
                srgb_profile,
                outputMode="RGB",
            )
        except (ImageCms.PyCMSError, OSError, TypeError, ValueError):
            # Malformed or unsupported profiles should not prevent an otherwise
            # valid image from being normalized.
            pass

    if alpha is None:
        return colour

    colour.putalpha(alpha)
    return colour


def normalize_image_to_webp(
    source: Path | BinaryIO,
    *,
    max_px: int,
    quality: int,
    max_pixels: int,
    formats: tuple[str, ...] | None = None,
) -> bytes:
    """Decode ``source`` by content and return metadata-free WebP bytes.

    The first frame is used for animated inputs. Orientation is applied before
    resizing to fit within ``max_px``, transparency is retained, and embedded
    colour is transformed to sRGB when Pillow can interpret the source profile.
    ``formats`` limits which Pillow formats are accepted; all are by default.
    """

    name = source.name if isinstance(source, Path) else "upload"
    try:
        with Image.open(source, formats=formats) as opened:
            width, height = opened.size
            if width * height > max_pixels:
                raise ImageProcessingError(
                    f"Image {name} exceeds the decoded pixel limit",
                    reason="image_exceeds_the_decoded_pixel_limit",
                )

            opened.seek(0)
            opened.load()
            oriented = ImageOps.exif_transpose(opened)
            normalized = _convert_to_srgb(oriented)
            normalized.thumbnail(
                (max_px, max_px),
                Image.Resampling.LANCZOS,
            )

            # Detach the pixels from Pillow's source info dictionary so EXIF,
            # GPS, ICC, and XMP cannot be copied to the browser-facing output.
            metadata_free = Image.frombytes(
                normalized.mode,
                normalized.size,
                normalized.tobytes(),
            )
            output = BytesIO()
            metadata_free.save(
                output,
                "WEBP",
                quality=quality,
                method=6,
            )
            return output.getvalue()
    except ImageProcessingError:
        raise
    except (
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
        UnidentifiedImageError,
        OSError,
        SyntaxError,
        ValueError,
    ) as error:
        raise ImageProcessingError(
            f"Could not decode {name} as an image",
            reason="could_not_decode_as_an_image",
        ) from error
