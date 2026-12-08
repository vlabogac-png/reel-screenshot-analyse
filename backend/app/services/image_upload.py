from __future__ import annotations

import io
import os
from dataclasses import dataclass

from PIL import Image, ImageOps, UnidentifiedImageError

from app.config import settings


ALLOWED_EXTENSIONS = {".heic", ".heif", ".png", ".jpg", ".jpeg"}
ALLOWED_MIME_TYPES = {"image/heic", "image/heif", "image/png", "image/jpeg", "application/octet-stream"}
FORMAT_TO_MIME = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "HEIF": "image/heif",
    "HEIC": "image/heic",
}


@dataclass
class ValidatedUpload:
    normalized_bytes: bytes
    storage_filename: str
    source_name: str
    source_mime_type: str
    source_size_bytes: int
    source_width: int
    source_height: int


class UploadValidationError(Exception):
    def __init__(self, status_code: int, code: str, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


class ImageUploadValidator:
    def validate(self, *, filename: str | None, content_type: str | None, payload: bytes) -> ValidatedUpload:
        source_name = (filename or "upload").strip() or "upload"
        extension = os.path.splitext(source_name)[1].lower()

        if extension and extension not in ALLOWED_EXTENSIONS:
            raise UploadValidationError(415, "FAILED_UNSUPPORTED_IMAGE_TYPE", "Unsupported image extension")

        if content_type and content_type.lower() not in ALLOWED_MIME_TYPES:
            raise UploadValidationError(415, "FAILED_UNSUPPORTED_IMAGE_TYPE", "Unsupported image MIME type")

        if len(payload) > settings.max_upload_bytes:
            raise UploadValidationError(413, "FAILED_IMAGE_TOO_LARGE", "Uploaded image exceeds size limit")

        try:
            with Image.open(io.BytesIO(payload)) as image:
                normalized = ImageOps.exif_transpose(image)
                image_format = (normalized.format or image.format or "").upper()
                if image_format not in FORMAT_TO_MIME:
                    raise UploadValidationError(415, "FAILED_UNSUPPORTED_IMAGE_TYPE", "Unsupported image format")

                width, height = normalized.size
                source_mime_type = FORMAT_TO_MIME[image_format]

                if normalized.mode not in {"RGB", "L"}:
                    normalized = normalized.convert("RGB")
                elif normalized.mode == "L":
                    normalized = normalized.convert("RGB")

                output_buffer = io.BytesIO()
                normalized.save(output_buffer, format="JPEG", quality=92)
                normalized_bytes = output_buffer.getvalue()

        except UploadValidationError:
            raise
        except Image.DecompressionBombError as exc:
            raise UploadValidationError(422, "FAILED_IMAGE_DECODE", "Image has too many pixels") from exc
        except (UnidentifiedImageError, OSError) as exc:
            raise UploadValidationError(422, "FAILED_IMAGE_DECODE", "Image could not be decoded") from exc

        storage_stem = os.path.splitext(os.path.basename(source_name))[0] or "upload"
        storage_filename = f"{storage_stem}.jpg"

        return ValidatedUpload(
            normalized_bytes=normalized_bytes,
            storage_filename=storage_filename,
            source_name=source_name,
            source_mime_type=source_mime_type,
            source_size_bytes=len(payload),
            source_width=width,
            source_height=height,
        )
