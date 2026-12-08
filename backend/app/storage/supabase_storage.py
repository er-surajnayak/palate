"""Supabase private bucket storage adapter (server-side service role only)."""

from __future__ import annotations

from pathlib import Path
import uuid

import httpx

from backend.app.storage.base import (
    StorageSecurityError,
    StoredObject,
    assert_tenant_storage_key,
    build_restaurant_storage_key,
    validate_upload_file,
)


class SupabaseObjectStorage:
    """Private Supabase Storage adapter using service-role credentials server-side only."""

    def __init__(
        self,
        supabase_url: str,
        service_role_key: str,
        bucket: str = "menu-uploads",
        max_size_mb: int = 20,
        timeout_seconds: float = 20.0,
    ) -> None:
        if not supabase_url or not service_role_key:
            raise ValueError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required.")
        self.base_url = f"{supabase_url.rstrip('/')}/storage/v1"
        self._service_role_key = service_role_key
        self.bucket = bucket
        self.max_size_mb = max_size_mb
        self.timeout_seconds = timeout_seconds

    def _headers(self, content_type: str | None = None) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self._service_role_key}",
            "apikey": self._service_role_key,
        }
        if content_type:
            headers["Content-Type"] = content_type
        return headers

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
        url = f"{self.base_url}/object/{self.bucket}/{key}"
        with httpx.Client(timeout=self.timeout_seconds) as client:
            resp = client.post(url, headers=self._headers(validated_mime), content=content)
        if resp.status_code >= 400:
            raise StorageSecurityError(f"Supabase upload failed ({resp.status_code}): {resp.text}")
        return StoredObject(
            storage_key=key,
            original_filename=Path(filename).name,
            content_type=validated_mime,
            size_bytes=len(content),
        )

    def download_bytes(self, restaurant_id: uuid.UUID, storage_key: str) -> bytes:
        assert_tenant_storage_key(restaurant_id, storage_key)
        url = f"{self.base_url}/object/{self.bucket}/{storage_key}"
        with httpx.Client(timeout=self.timeout_seconds) as client:
            resp = client.get(url, headers=self._headers())
        if resp.status_code >= 400:
            raise FileNotFoundError(f"Supabase download failed ({resp.status_code})")
        return resp.content

    def delete_object(self, restaurant_id: uuid.UUID, storage_key: str) -> None:
        assert_tenant_storage_key(restaurant_id, storage_key)
        url = f"{self.base_url}/object/{self.bucket}/{storage_key}"
        with httpx.Client(timeout=self.timeout_seconds) as client:
            resp = client.delete(url, headers=self._headers())
        if resp.status_code >= 400 and resp.status_code != 404:
            raise StorageSecurityError(f"Supabase delete failed ({resp.status_code})")

    def create_signed_url(
        self,
        restaurant_id: uuid.UUID,
        storage_key: str,
        expires_in_seconds: int = 300,
    ) -> str:
        assert_tenant_storage_key(restaurant_id, storage_key)
        url = f"{self.base_url}/object/sign/{self.bucket}/{storage_key}"
        with httpx.Client(timeout=self.timeout_seconds) as client:
            resp = client.post(
                url,
                headers=self._headers("application/json"),
                json={"expiresIn": max(1, expires_in_seconds)},
            )
        if resp.status_code >= 400:
            raise StorageSecurityError(f"Supabase signed URL failed ({resp.status_code})")
        data = resp.json()
        signed_path = data.get("signedURL", "")
        if signed_path.startswith("/"):
            return f"{self.base_url}{signed_path}"
        return f"{self.base_url}/{signed_path}"
