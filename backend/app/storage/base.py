"""Provider-independent private object storage interface and validation helpers."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Protocol
import uuid

ALLOWED_UPLOAD_EXTENSIONS: dict[str, set[str]] = {
    ".jpg": {"image/jpeg"},
    ".jpeg": {"image/jpeg"},
    ".png": {"image/png"},
    ".webp": {"image/webp"},
    ".pdf": {"application/pdf"},
    ".csv": {"text/csv", "application/csv", "text/plain", "application/vnd.ms-excel"},
    ".xlsx": {
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/octet-stream",
    },
    ".json": {"application/json", "text/json", "text/plain"},
}


class StorageSecurityError(ValueError):
    """Raised when an upload or access violates path, tenant, MIME, or size rules."""


@dataclass(frozen=True)
class StoredObject:
    storage_key: str
    original_filename: str
    content_type: str
    size_bytes: int


def build_restaurant_storage_key(restaurant_id: uuid.UUID, filename: str) -> str:
    """Generate a safe, restaurant-scoped storage key with server-generated UUID prefix."""
    base = Path(filename).name
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._") or "menu_file"
    return f"restaurants/{restaurant_id}/{uuid.uuid4().hex}_{safe}"


def assert_tenant_storage_key(restaurant_id: uuid.UUID, storage_key: str) -> None:
    """Prevent path traversal and cross-restaurant object access."""
    if ".." in storage_key or storage_key.startswith("/"):
        raise StorageSecurityError("Invalid storage key path.")
    expected_prefix = f"restaurants/{restaurant_id}/"
    if not storage_key.startswith(expected_prefix):
        raise StorageSecurityError("Access denied: storage key does not belong to this restaurant.")


def validate_upload_file(
    filename: str,
    content: bytes,
    content_type: str | None,
    max_size_mb: int = 20,
) -> str:
    """Validate extension, MIME type, non-empty content, and size limit."""
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_UPLOAD_EXTENSIONS:
        raise StorageSecurityError(f"Unsupported upload extension '{ext}'.")
    if not content:
        raise StorageSecurityError(f"Uploaded file '{Path(filename).name}' is empty.")
    if len(content) > max_size_mb * 1024 * 1024:
        raise StorageSecurityError(f"Uploaded file exceeds {max_size_mb} MB limit.")

    norm_mime = (content_type or "").split(";", 1)[0].strip().lower()
    if norm_mime and norm_mime not in ALLOWED_UPLOAD_EXTENSIONS[ext]:
        raise StorageSecurityError(
            f"MIME type '{norm_mime}' does not match extension '{ext}'."
        )
    return norm_mime or next(iter(ALLOWED_UPLOAD_EXTENSIONS[ext]))


class ObjectStorage(Protocol):
    """Provider-independent private object storage interface."""

    def upload_bytes(
        self,
        restaurant_id: uuid.UUID,
        filename: str,
        content: bytes,
        content_type: str | None = None,
    ) -> StoredObject: ...

    def download_bytes(self, restaurant_id: uuid.UUID, storage_key: str) -> bytes: ...

    def delete_object(self, restaurant_id: uuid.UUID, storage_key: str) -> None: ...

    def create_signed_url(
        self,
        restaurant_id: uuid.UUID,
        storage_key: str,
        expires_in_seconds: int = 300,
    ) -> str: ...
