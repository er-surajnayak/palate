"""Image validation and hashing utilities for menu ingestion."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, UnidentifiedImageError

SUPPORTED_IMAGE_EXTENSIONS: dict[str, str] = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}


class ImageValidationError(ValueError):
    """Raised when a menu image fails format, size, or integrity validation."""


@dataclass(frozen=True)
class ValidatedImage:
    """Metadata for a validated menu image."""

    path: Path
    mime_type: str
    size_bytes: int
    sha256: str


def validate_menu_image(image_path: Path, max_size_mb: int = 20) -> ValidatedImage:
    """Validate image existence, extension, byte size, and PIL readability."""
    if not image_path.exists() or not image_path.is_file():
        raise ImageValidationError(f"Image file not found: {image_path}")

    ext = image_path.suffix.lower()
    if ext not in SUPPORTED_IMAGE_EXTENSIONS:
        supported = ", ".join(sorted(SUPPORTED_IMAGE_EXTENSIONS))
        raise ImageValidationError(
            f"Unsupported image format '{ext}' for {image_path.name}. Supported: {supported}"
        )

    size_bytes = image_path.stat().st_size
    if size_bytes == 0:
        raise ImageValidationError(f"Image file is empty: {image_path.name}")

    max_bytes = max_size_mb * 1024 * 1024
    if size_bytes > max_bytes:
        raise ImageValidationError(
            f"Image '{image_path.name}' ({size_bytes / (1024 * 1024):.2f} MB) "
            f"exceeds maximum allowed size of {max_size_mb} MB."
        )

    try:
        with Image.open(image_path) as img:
            img.verify()
    except (UnidentifiedImageError, OSError) as exc:
        raise ImageValidationError(f"Corrupt or unreadable image '{image_path.name}': {exc}") from exc

    sha256 = hashlib.sha256(image_path.read_bytes()).hexdigest()
    return ValidatedImage(
        path=image_path,
        mime_type=SUPPORTED_IMAGE_EXTENSIONS[ext],
        size_bytes=size_bytes,
        sha256=sha256,
    )
