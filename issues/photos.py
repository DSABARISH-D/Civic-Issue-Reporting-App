import logging
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from uuid import uuid4

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from PIL import Image, ImageOps
from rest_framework.exceptions import APIException, ValidationError

from .models import IssueImage

MAX_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 16_000_000
FORMATS = {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"}
logger = logging.getLogger("civicconnect.photos")


class UploadTooLarge(APIException):
    status_code = 413
    default_code = "upload_too_large"
    default_detail = "Use up to three photos, each at most 5 MiB and 16 megapixels."


class PhotoUnavailable(APIException):
    status_code = 503
    default_code = "photo_unavailable"
    default_detail = "Photo storage is unavailable. Please retry later."


@dataclass(frozen=True)
class Photo:
    original_checksum: str
    data: bytes


def prepare_photo(upload):
    if upload.size > MAX_BYTES:
        raise UploadTooLarge()
    if upload.content_type not in FORMATS:
        raise ValidationError("Choose a JPEG, PNG or WebP image.")

    original = upload.read()
    try:
        with Image.open(BytesIO(original), formats=list(FORMATS.values())) as source:
            if source.width * source.height > MAX_PIXELS:
                raise UploadTooLarge()
            if source.format != FORMATS[upload.content_type] or getattr(
                source, "is_animated", False
            ):
                raise ValidationError(
                    "Choose a single still photo of the declared type."
                )

            ImageOps.exif_transpose(source, in_place=True)
            if source.has_transparency_data:
                pixels = Image.new("RGB", source.size, "white")
                rgba = source.convert("RGBA")
                pixels.paste(rgba, mask=rgba.getchannel("A"))
            else:
                pixels = source.convert("RGB")
            pixels.info.clear()
            for quality in (85, 65, 40):
                output = BytesIO()
                pixels.save(output, "JPEG", quality=quality)
                if output.tell() <= MAX_BYTES:
                    return Photo(sha256(original).hexdigest(), output.getvalue())
    except Image.DecompressionBombError as exc:
        raise UploadTooLarge() from exc
    except (OSError, ValueError, SyntaxError) as exc:
        raise ValidationError("The photo could not be decoded.") from exc
    raise UploadTooLarge()


def delete_photo(key):
    try:
        default_storage.delete(key)
    except OSError:
        logger.error("Could not remove an uncommitted report photo.")


def store_photo(photo, folder, cleanup):
    key = f"{folder}/{uuid4().hex}.jpg"
    try:
        key = default_storage.save(key, ContentFile(photo.data))
    except OSError as exc:
        delete_photo(key)
        raise PhotoUnavailable() from exc
    cleanup.callback(delete_photo, key)
    return key


def save_photo(issue, photo, position, cleanup):
    key = store_photo(photo, "reports", cleanup)
    IssueImage.objects.create(
        issue=issue,
        object_key=key,
        content_type="image/jpeg",
        byte_count=len(photo.data),
        checksum=sha256(photo.data).hexdigest(),
        position=position,
    )
