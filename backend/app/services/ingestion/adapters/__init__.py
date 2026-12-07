"""Format-specific menu ingestion adapters."""

from backend.app.services.ingestion.adapters.base import (
    AdapterResult,
    FileSecurityError,
    MenuFormatAdapter,
    sanitize_filename,
)
from backend.app.services.ingestion.adapters.image_adapter import ImageMenuAdapter
from backend.app.services.ingestion.adapters.json_adapter import JsonMenuAdapter
from backend.app.services.ingestion.adapters.pdf_adapter import PdfMenuAdapter
from backend.app.services.ingestion.adapters.tabular_adapter import TabularMenuAdapter

__all__ = [
    "AdapterResult",
    "FileSecurityError",
    "ImageMenuAdapter",
    "JsonMenuAdapter",
    "MenuFormatAdapter",
    "PdfMenuAdapter",
    "TabularMenuAdapter",
    "sanitize_filename",
]
