"""Base adapter protocol, result container, and file safety helpers."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re
from typing import Protocol

from backend.app.schemas.extraction import PageExtractionResult, PageExtractionSummary
from backend.app.schemas.updates import ColumnMappingPreview


class FileSecurityError(ValueError):
    """Raised when an uploaded file fails safety, size, or format checks."""


def sanitize_filename(filename: str) -> str:
    """Strip path traversal components and unsafe characters from a filename."""
    base = Path(filename).name
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._")
    return cleaned or "uploaded_file"


def validate_file_basics(path: Path, max_size_mb: int = 20) -> int:
    """Validate file existence, non-emptiness, and byte-size limit."""
    if not path.exists() or not path.is_file():
        raise FileSecurityError(f"File not found: {path}")
    size_bytes = path.stat().st_size
    if size_bytes == 0:
        raise FileSecurityError(f"File is empty: {path.name}")
    if size_bytes > max_size_mb * 1024 * 1024:
        raise FileSecurityError(
            f"File '{path.name}' exceeds maximum allowed size of {max_size_mb} MB."
        )
    return size_bytes


@dataclass
class AdapterResult:
    """Standardised output from any format-specific ingestion adapter."""

    pages: list[PageExtractionResult] = field(default_factory=list)
    mapping_previews: list[ColumnMappingPreview] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    api_calls: int = 0
    cache_hits: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    failed_pages: list[int] = field(default_factory=list)
    page_summaries: list[PageExtractionSummary] = field(default_factory=list)


class MenuFormatAdapter(Protocol):
    """Protocol implemented by all format-specific ingestion adapters."""

    def supports(self, path: Path) -> bool:
        """Return True if this adapter handles the given file path."""
        ...

    def ingest(
        self,
        path: Path,
        start_page: int = 1,
        column_mapping: dict[str, str] | None = None,
    ) -> AdapterResult:
        """Parse the file into standardised PageExtractionResult objects."""
        ...
