"""Application configuration for Palate ingestion pipeline."""

from pathlib import Path
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Environment-driven settings for Palate Phase 1."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    gemini_api_key: str = Field(default="", alias="GEMINI_API_KEY")
    gemini_model: str = Field(default="gemini-2.5-flash", alias="GEMINI_MODEL")

    database_url: str = Field(default="", alias="DATABASE_URL")
    database_echo: bool = Field(default=False, alias="DATABASE_ECHO")
    database_pool_size: int = Field(default=5, alias="DATABASE_POOL_SIZE")
    database_max_overflow: int = Field(default=10, alias="DATABASE_MAX_OVERFLOW")

    palate_cache_dir: Path = Field(default=Path(".cache/ingestion"), alias="PALATE_CACHE_DIR")
    palate_max_image_size_mb: int = Field(default=20, alias="PALATE_MAX_IMAGE_SIZE_MB")
    palate_max_file_size_mb: int = Field(default=20, alias="PALATE_MAX_FILE_SIZE_MB")
    palate_max_pdf_pages: int = Field(default=50, alias="PALATE_MAX_PDF_PAGES")
    palate_max_spreadsheet_rows: int = Field(default=5000, alias="PALATE_MAX_SPREADSHEET_ROWS")
    palate_pdf_min_text_chars: int = Field(default=40, alias="PALATE_PDF_MIN_TEXT_CHARS")
    palate_max_retries: int = Field(default=3, alias="PALATE_MAX_RETRIES")


def get_settings() -> Settings:
    """Return a loaded Settings instance."""
    return Settings()
