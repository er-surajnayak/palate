"""Local filesystem private storage adapter for development."""

from __future__ import annotations

import hashlib
import hmac
from pathlib import Path
import time
import uuid

from backend.app.storage.base import (
    StorageSecurityError,
    StoredObject,
    assert_tenant_storage_key,
    build_restaurant_storage_key,
    validate_upload_file,
)


class LocalObjectStorage:
    """Stores private uploaded menu files on the local filesystem."""

    def __init__(
        self,
        root_dir: Path,
        max_size_mb: int = 20,
        signing_secret: str = "palate-local-dev-signing-key",
    ) -> None:
        self.root_dir = root_dir.resolve()
        self.max_size_mb = max_size_mb
        self._signing_secret = signing_secret.encode("utf-8")

    def _resolve_safe_path(self, storage_key: str) -> Path:
        target = (self.root_dir / storage_key).resolve()
        if not str(target).startswith(str(self.root_dir)):
            raise StorageSecurityError("Path traversal detected.")
        return target

    def upload_bytes(
        self,
        restaurant_id: uuid.UUID,
        filename: str,
        content: bytes,
        content_type: str | None = None,
    ) -> StoredObject:
        validated_mime = validate_upload_file(
            filename, content, content_type, max_size_mb=self.max_size_mb
        )
        key = build_restaurant_storage_key(restaurant_id, filename)
        target = self._resolve_safe_path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        return StoredObject(
            storage_key=key,
            original_filename=Path(filename).name,
            content_type=validated_mime,
            size_bytes=len(content),
        )

    def download_bytes(self, restaurant_id: uuid.UUID, storage_key: str) -> bytes:
        assert_tenant_storage_key(restaurant_id, storage_key)
        target = self._resolve_safe_path(storage_key)
        if not target.exists() or not target.is_file():
            raise FileNotFoundError(f"Object not found: {storage_key}")
        return target.read_bytes()

    def delete_object(self, restaurant_id: uuid.UUID, storage_key: str) -> None:
        assert_tenant_storage_key(restaurant_id, storage_key)
        target = self._resolve_safe_path(storage_key)
        if target.exists() and target.is_file():
            target.unlink()

    def create_signed_url(
        self,
        restaurant_id: uuid.UUID,
        storage_key: str,
        expires_in_seconds: int = 300,
    ) -> str:
        assert_tenant_storage_key(restaurant_id, storage_key)
        exp = int(time.time()) + max(1, expires_in_seconds)
        msg = f"{storage_key}:{exp}".encode("utf-8")
        sig = hmac.new(self._signing_secret, msg, hashlib.sha256).hexdigest()
        return f"local://storage/{storage_key}?exp={exp}&sig={sig}"
