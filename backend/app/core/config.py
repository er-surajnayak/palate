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

    palate_env: str = Field(default="local", alias="PALATE_ENV")
    palate_enable_dev_auth: bool = Field(default=False, alias="PALATE_ENABLE_DEV_AUTH")

    gemini_api_key: str = Field(default="", alias="GEMINI_API_KEY")
    gemini_model: str = Field(default="gemini-2.5-flash", alias="GEMINI_MODEL")

    database_url: str = Field(default="", alias="DATABASE_URL")
    test_database_url: str = Field(default="", alias="TEST_DATABASE_URL")
    database_echo: bool = Field(default=False, alias="DATABASE_ECHO")
    database_pool_size: int = Field(default=5, alias="DATABASE_POOL_SIZE")
    database_max_overflow: int = Field(default=10, alias="DATABASE_MAX_OVERFLOW")

    # Supabase Auth & Storage
    supabase_url: str = Field(default="", alias="SUPABASE_URL")
    supabase_anon_key: str = Field(default="", alias="SUPABASE_ANON_KEY")
    supabase_service_role_key: str = Field(default="", alias="SUPABASE_SERVICE_ROLE_KEY")
    supabase_jwt_audience: str = Field(default="authenticated", alias="SUPABASE_JWT_AUDIENCE")
    supabase_storage_bucket: str = Field(default="menu-uploads", alias="SUPABASE_STORAGE_BUCKET")

    # Storage & API settings
    palate_storage_backend: str = Field(default="local", alias="PALATE_STORAGE_BACKEND")
    palate_local_storage_dir: Path = Field(default=Path(".storage/uploads"), alias="PALATE_LOCAL_STORAGE_DIR")
    palate_cors_origins: str = Field(
        default="http://localhost:3000,http://127.0.0.1:3000",
        alias="PALATE_CORS_ORIGINS",
    )
    palate_max_upload_files: int = Field(default=20, alias="PALATE_MAX_UPLOAD_FILES")
    palate_rate_limit_ingest_per_min: int = Field(default=10, alias="PALATE_RATE_LIMIT_INGEST_PER_MIN")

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
