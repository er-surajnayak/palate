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

    palate_cache_dir: Path = Field(default=Path(".cache/ingestion"), alias="PALATE_CACHE_DIR")
    palate_max_image_size_mb: int = Field(default=20, alias="PALATE_MAX_IMAGE_SIZE_MB")
    palate_max_retries: int = Field(default=3, alias="PALATE_MAX_RETRIES")


def get_settings() -> Settings:
    """Return a loaded Settings instance."""
    return Settings()
