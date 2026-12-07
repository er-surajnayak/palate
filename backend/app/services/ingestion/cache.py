"""Local file cache for per-page menu extraction results."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from backend.app.schemas.extraction import PageExtractionResult

CACHE_SCHEMA_VERSION = "v2"


class ExtractionCache:
    """Caches validated PageExtractionResult objects keyed by image hash, model, and prompt version."""

    def __init__(self, cache_dir: Path) -> None:
        self.cache_dir = cache_dir

    def _cache_key(self, image_sha256: str, model_name: str, prompt_version: str) -> str:
        raw = f"{CACHE_SCHEMA_VERSION}:{model_name}:{prompt_version}:{image_sha256}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def _cache_path(self, image_sha256: str, model_name: str, prompt_version: str) -> Path:
        return self.cache_dir / f"{self._cache_key(image_sha256, model_name, prompt_version)}.json"

    def get(
        self,
        image_sha256: str,
        model_name: str,
        prompt_version: str = "v2",
    ) -> PageExtractionResult | None:
        """Return cached PageExtractionResult if present and valid, else None."""
        path = self._cache_path(image_sha256, model_name, prompt_version)
        if not path.exists():
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            return PageExtractionResult.model_validate(payload)
        except Exception:
            return None

    def set(
        self,
        image_sha256: str,
        model_name: str,
        result: PageExtractionResult,
        prompt_version: str = "v2",
    ) -> Path:
        """Persist a validated PageExtractionResult to the local cache."""
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        path = self._cache_path(image_sha256, model_name, prompt_version)
        path.write_text(result.model_dump_json(indent=2), encoding="utf-8")
        return path
