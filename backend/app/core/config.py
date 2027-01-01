"""Application configuration for Palate ingestion pipeline."""

from pathlib import Path
import re
from pydantic import Field, model_validator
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
    palate_chef_jwt_secret: str = Field(default="", alias="PALATE_CHEF_JWT_SECRET")

    gemini_api_key: str = Field(default="", alias="GEMINI_API_KEY")
    groq_api_key: str = Field(default="", alias="GROQ_API_KEY")
    groq_model_name: str = Field(default="openai/gpt-oss-20b", alias="GROQ_MODEL_NAME")
    groq_whisper_model: str = Field(default="whisper-large-v3-turbo", alias="GROQ_WHISPER_MODEL")
    gemini_model: str = Field(default="gemini-2.5-flash", alias="GEMINI_MODEL")

    database_url: str = Field(default="", alias="DATABASE_URL")
    test_database_url: str = Field(default="", alias="TEST_DATABASE_URL")
    database_echo: bool = Field(default=False, alias="DATABASE_ECHO")
    database_pool_size: int = Field(default=5, alias="DATABASE_POOL_SIZE")
    database_max_overflow: int = Field(default=10, alias="DATABASE_MAX_OVERFLOW")

    # Supabase Auth & Storage
    supabase_project_ref: str = Field(default="", alias="SUPABASE_PROJECT_REF")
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
    palate_rate_limit_chat_per_min: int = Field(default=30, alias="PALATE_RATE_LIMIT_CHAT_PER_MIN")
    palate_ai_architecture: str = Field(default="adaptive_hybrid", alias="PALATE_AI_ARCHITECTURE")

    # Unhandled-error alerting (optional generic webhook; unset = strict no-op,
    # no paid signup required — any HTTPS JSON webhook works).
    palate_error_alert_webhook_url: str = Field(
        default="", alias="PALATE_ERROR_ALERT_WEBHOOK_URL"
    )
    palate_error_alert_timeout_seconds: float = Field(
        default=2.0, alias="PALATE_ERROR_ALERT_TIMEOUT_SECONDS"
    )
    palate_error_alert_cooldown_seconds: float = Field(
        default=60.0, alias="PALATE_ERROR_ALERT_COOLDOWN_SECONDS"
    )

    palate_cache_dir: Path = Field(default=Path(".cache/ingestion"), alias="PALATE_CACHE_DIR")
    palate_max_image_size_mb: int = Field(default=20, alias="PALATE_MAX_IMAGE_SIZE_MB")
    palate_max_file_size_mb: int = Field(default=20, alias="PALATE_MAX_FILE_SIZE_MB")
    palate_max_pdf_pages: int = Field(default=50, alias="PALATE_MAX_PDF_PAGES")
    palate_max_spreadsheet_rows: int = Field(default=5000, alias="PALATE_MAX_SPREADSHEET_ROWS")
    palate_pdf_min_text_chars: int = Field(default=40, alias="PALATE_PDF_MIN_TEXT_CHARS")
    palate_max_retries: int = Field(default=3, alias="PALATE_MAX_RETRIES")

    # Subscription entitlements (Slice A1 — pricing/credits TBD, no free plan)
    palate_subscription_trial_days: int = Field(default=30, alias="PALATE_SUBSCRIPTION_TRIAL_DAYS")
    palate_subscription_default_trial_plan: str = Field(
        default="starter", alias="PALATE_SUBSCRIPTION_DEFAULT_TRIAL_PLAN"
    )
    palate_entitlements_config_path: str = Field(default="", alias="PALATE_ENTITLEMENTS_CONFIG_PATH")
    palate_entitlements_json: str = Field(default="", alias="PALATE_ENTITLEMENTS_JSON")

    @model_validator(mode="after")
    def _validate_subscription_settings(self) -> "Settings":
        """Enforce paid-only trial plan configuration with positive duration."""
        if self.palate_subscription_trial_days < 1:
            raise ValueError("PALATE_SUBSCRIPTION_TRIAL_DAYS must be >= 1.")
        plan = self.palate_subscription_default_trial_plan.strip().lower()
        if plan == "free":
            raise ValueError(
                "Free plan is prohibited; allowed paid plans are starter, professional, enterprise."
            )
        if plan not in {"starter", "professional", "enterprise"}:
            raise ValueError(
                f"Invalid PALATE_SUBSCRIPTION_DEFAULT_TRIAL_PLAN '{plan}'. "
                "Allowed paid plans are starter, professional, enterprise."
            )
        self.palate_subscription_default_trial_plan = plan
        return self

    @model_validator(mode="after")
    def _validate_supabase_project_identity(self) -> "Settings":
        """Prevent mismatched Supabase URL, project ref, and hosted DB connections."""
        ref = self.supabase_project_ref.strip()
        if ref and self.supabase_url:
            expected_prefix = f"https://{ref}.supabase.co"
            if not self.supabase_url.rstrip("/").startswith(expected_prefix):
                raise ValueError(
                    f"SUPABASE_URL ({self.supabase_url}) does not match SUPABASE_PROJECT_REF ({ref})."
                )
        if ref and self.database_url and ("supabase.co" in self.database_url or "supabase.com" in self.database_url):
            if ref not in self.database_url:
                raise ValueError(
                    f"DATABASE_URL points to a Supabase host that does not match SUPABASE_PROJECT_REF ({ref})."
                )
        if self.supabase_url and self.database_url and ("supabase.co" in self.database_url or "supabase.com" in self.database_url):
            m = re.match(r"https://([a-z0-9]+)\.supabase\.co", self.supabase_url.strip())
            if m and m.group(1) not in self.database_url:
                raise ValueError(
                    "SUPABASE_URL project ref does not match Supabase DATABASE_URL project ref."
                )
        return self


def get_settings() -> Settings:
    """Return a loaded Settings instance."""
    return Settings()
