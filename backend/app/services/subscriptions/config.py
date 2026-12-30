"""Validated config-driven SaaS subscription entitlement catalog (paid tiers only; pricing/credits TBD)."""

from __future__ import annotations

from enum import Enum
import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from backend.app.core.config import Settings, get_settings


class PlanCode(str, Enum):
    """Canonical paid-only Palate SaaS subscription tiers (NO free tier)."""

    STARTER = "starter"
    PROFESSIONAL = "professional"
    ENTERPRISE = "enterprise"


class SubscriptionStatus(str, Enum):
    """Canonical subscription lifecycle states."""

    TRIALING = "trialing"
    ACTIVE = "active"
    PAST_DUE = "past_due"
    TRIAL_EXPIRED = "trial_expired"
    CANCELED = "canceled"
    SUSPENDED = "suspended"


class PricingStatus(str, Enum):
    """Commercial pricing status (strictly TBD in Slice A)."""

    TBD = "tbd"
    CUSTOM_QUOTE = "custom_quote"
    ACTIVE_RATE_CARD = "active_rate_card"


class EntitlementErrorCode(str, Enum):
    """Standardized error codes for entitlement, expiry, quota, and lifecycle denials."""

    FEATURE_NOT_ENTITLED = "FEATURE_NOT_ENTITLED"
    PLAN_LIMIT_REACHED = "PLAN_LIMIT_REACHED"
    TRIAL_EXPIRED = "TRIAL_EXPIRED"
    SUBSCRIPTION_CANCELED = "SUBSCRIPTION_CANCELED"
    SUBSCRIPTION_SUSPENDED = "SUBSCRIPTION_SUSPENDED"
    ACTIVATION_REQUIRES_OPERATOR = "ACTIVATION_REQUIRES_OPERATOR"
    DOWNGRADE_EXCEEDS_RESTAURANT_LIMIT = "DOWNGRADE_EXCEEDS_RESTAURANT_LIMIT"
    CONCURRENCY_CONFLICT = "CONCURRENCY_CONFLICT"
    SUBSCRIPTION_REQUIRED = "SUBSCRIPTION_REQUIRED"
    CHEF_FORBIDDEN = "CHEF_FORBIDDEN"
    CREDITS_EXHAUSTED = "CREDITS_EXHAUSTED"


QUOTA_FEATURE_KEYS: frozenset[str] = frozenset(
    {
        "max_restaurants",
        "max_tables_per_restaurant",
        "max_kitchen_managers_per_restaurant",
        "max_scheduled_reports_per_restaurant",
        "max_ai_insights_per_hour",
        "agent_credits_monthly",
    }
)

BOOLEAN_FEATURE_KEYS: frozenset[str] = frozenset(
    {
        "menu_management",
        "live_guest_ordering_kds",
        "offline_billing_receipts_kot",
        "ai_menu_studio_voice",
        "ask_palate_ai_concierge",
        "palate_ai_agent",
        "analytics_core",
        "analytics_ask_palate_telemetry",
        "bi_menu_engineering_forecasting",
        "bi_exports_and_scheduled_reports",
        "multi_restaurant_portfolio",
        "custom_branding_white_label",
        "priority_support_sla",
    }
)

ALL_FEATURE_KEYS: frozenset[str] = QUOTA_FEATURE_KEYS | BOOLEAN_FEATURE_KEYS

DEFAULT_ENTITLEMENTS_PATH: Path = (
    Path(__file__).resolve().parents[2] / "config" / "plan_entitlements.json"
)

_EXPECTED_PLAN_SET: frozenset[PlanCode] = frozenset(
    {PlanCode.STARTER, PlanCode.PROFESSIONAL, PlanCode.ENTERPRISE}
)


class EntitlementConfigError(ValueError):
    """Raised when entitlement matrix JSON or override configuration fails validation."""


class TrialDefaults(BaseModel):
    """Default trial parameters for new owner accounts."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    duration_days: int = Field(ge=1)
    default_plan_code: PlanCode

    @field_validator("enabled", mode="before")
    @classmethod
    def _strict_bool(cls, v: Any) -> bool:
        if not isinstance(v, bool):
            raise ValueError("trial_defaults.enabled must be a boolean.")
        return v

    @field_validator("duration_days", mode="before")
    @classmethod
    def _strict_int(cls, v: Any) -> int:
        if isinstance(v, bool) or not isinstance(v, int):
            raise ValueError("trial_defaults.duration_days must be an integer >= 1.")
        return v


class EntitlementValues(BaseModel):
    """Typed entitlement matrix for a single paid plan tier."""

    model_config = ConfigDict(extra="forbid")

    # Quota keys (non-negative int, or None for unlimited)
    max_restaurants: int | None
    max_tables_per_restaurant: int | None
    max_kitchen_managers_per_restaurant: int | None
    max_scheduled_reports_per_restaurant: int | None
    max_ai_insights_per_hour: int | None
    # Palate AI Agent monthly credit allowance (config default; final numbers TBD).
    agent_credits_monthly: int | None

    # Boolean feature flags
    menu_management: bool
    live_guest_ordering_kds: bool
    offline_billing_receipts_kot: bool
    ai_menu_studio_voice: bool
    ask_palate_ai_concierge: bool
    palate_ai_agent: bool
    analytics_core: bool
    analytics_ask_palate_telemetry: bool
    bi_menu_engineering_forecasting: bool
    bi_exports_and_scheduled_reports: bool
    multi_restaurant_portfolio: bool
    custom_branding_white_label: bool
    priority_support_sla: bool

    @field_validator(
        "max_restaurants",
        "max_tables_per_restaurant",
        "max_kitchen_managers_per_restaurant",
        "max_scheduled_reports_per_restaurant",
        "max_ai_insights_per_hour",
        "agent_credits_monthly",
        mode="before",
    )
    @classmethod
    def _validate_quota(cls, v: Any) -> int | None:
        if v is None:
            return None
        if isinstance(v, bool) or not isinstance(v, int):
            raise ValueError("Quota entitlement must be a non-negative integer or null (unlimited).")
        if v < 0:
            raise ValueError("Quota entitlement must be >= 0 or null (unlimited).")
        return v

    @field_validator(
        "menu_management",
        "live_guest_ordering_kds",
        "offline_billing_receipts_kot",
        "ai_menu_studio_voice",
        "ask_palate_ai_concierge",
        "palate_ai_agent",
        "analytics_core",
        "analytics_ask_palate_telemetry",
        "bi_menu_engineering_forecasting",
        "bi_exports_and_scheduled_reports",
        "multi_restaurant_portfolio",
        "custom_branding_white_label",
        "priority_support_sla",
        mode="before",
    )
    @classmethod
    def _validate_bool_flag(cls, v: Any) -> bool:
        if not isinstance(v, bool):
            raise ValueError("Boolean feature entitlement must be true or false.")
        return v


class PlanDefinition(BaseModel):
    """Single paid tier definition with pricing and credits strictly TBD."""

    model_config = ConfigDict(extra="forbid")

    plan_code: PlanCode
    display_name: str = Field(min_length=1, max_length=64)
    pricing_status: Literal["tbd"]
    pricing_configured: Literal[False]
    currency: Literal[None] = None
    monthly_price_minor: Literal[None] = None
    annual_price_minor: Literal[None] = None
    credits_status: Literal["tbd"]
    credits_configured: Literal[False]
    included_credits_monthly: Literal[None] = None
    entitlements: EntitlementValues


class CreditConversionRates(BaseModel):
    """Configurable unit-to-credit conversion rates (strictly null/TBD by default)."""

    model_config = ConfigDict(extra="forbid")

    credits_per_1k_input_tokens: float | None = None
    credits_per_1k_output_tokens: float | None = None
    credits_per_embedding_item: float | None = None
    credits_per_stt_second: float | None = None
    credits_per_extraction_page: float | None = None

    @field_validator(
        "credits_per_1k_input_tokens",
        "credits_per_1k_output_tokens",
        "credits_per_embedding_item",
        "credits_per_stt_second",
        "credits_per_extraction_page",
        mode="before",
    )
    @classmethod
    def _validate_rate(cls, v: Any) -> float | None:
        if v is None:
            return None
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise ValueError("Credit conversion rate must be a non-negative number or null.")
        if v < 0:
            raise ValueError("Credit conversion rate must be >= 0 or null.")
        return float(v)


class AgentActionWeights(BaseModel):
    """Palate AI Agent credit cost per action type (config defaults; final numbers TBD).

    Usage is credit-based, never per-question: heavier actions cost more credits.
    """

    model_config = ConfigDict(extra="forbid")

    chat: int = Field(default=3, ge=0)
    voice_chat: int = Field(default=5, ge=0)
    insight: int = Field(default=8, ge=0)
    action_execute: int = Field(default=2, ge=0)


class CreditMeteringConfig(BaseModel):
    """Config-driven AI credit metering and enforcement policy (conversion TBD by default)."""

    model_config = ConfigDict(extra="forbid")

    conversion_status: Literal["tbd", "configured"] = "tbd"
    conversion_configured: bool = False
    charge_on_failure: bool = False
    soft_warn_threshold_ratio: float = 0.8
    hard_stop_when_credits_configured: bool = True
    # Agent credit allowances/weights are config defaults until Suraj finalises numbers.
    agent_credits_status: Literal["config_default_tbd", "configured"] = "config_default_tbd"
    agent_action_weights: AgentActionWeights = Field(default_factory=AgentActionWeights)
    rates: CreditConversionRates = Field(default_factory=CreditConversionRates)

    @field_validator("conversion_configured", "charge_on_failure", "hard_stop_when_credits_configured", mode="before")
    @classmethod
    def _strict_bool(cls, v: Any) -> bool:
        if not isinstance(v, bool):
            raise ValueError("Credit metering boolean flags must be true or false.")
        return v

    @field_validator("soft_warn_threshold_ratio", mode="before")
    @classmethod
    def _validate_ratio(cls, v: Any) -> float:
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise ValueError("soft_warn_threshold_ratio must be a number in (0, 1].")
        val = float(v)
        if val <= 0.0 or val > 1.0:
            raise ValueError("soft_warn_threshold_ratio must be > 0.0 and <= 1.0.")
        return val

    @model_validator(mode="after")
    def _validate_tbd_consistency(self) -> "CreditMeteringConfig":
        if self.conversion_status == "tbd":
            if self.conversion_configured:
                raise ValueError("conversion_configured must be false when conversion_status is 'tbd'.")
            rate_values = self.rates.model_dump().values()
            if any(rate is not None for rate in rate_values):
                raise ValueError("All conversion rates must be null when conversion_status is 'tbd'.")
        elif not self.conversion_configured:
            raise ValueError("conversion_configured must be true when conversion_status is 'configured'.")
        return self


class EntitlementConfig(BaseModel):
    """Top-level validated subscription entitlement configuration."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = Field(min_length=1, max_length=32)
    pricing_status: Literal["tbd"]
    credits_status: Literal["tbd"]
    credit_metering: CreditMeteringConfig = Field(default_factory=CreditMeteringConfig)
    trial_defaults: TrialDefaults
    plans: dict[PlanCode, PlanDefinition]

    @model_validator(mode="after")
    def _validate_exact_paid_tiers(self) -> "EntitlementConfig":
        if frozenset(self.plans.keys()) != _EXPECTED_PLAN_SET:
            raise ValueError(
                "plans must define the exact paid tier set: starter, professional, enterprise (no free tier)."
            )
        for key, definition in self.plans.items():
            if definition.plan_code != key:
                raise ValueError(
                    f"Plan key '{key.value}' does not match definition.plan_code '{definition.plan_code.value}'."
                )
        return self


def parse_plan_code(raw: str | PlanCode) -> PlanCode:
    """Parse and validate a paid plan code, explicitly rejecting 'free'."""
    if isinstance(raw, PlanCode):
        return raw
    if not isinstance(raw, str):
        raise ValueError("plan_code must be a string.")
    normalized = raw.strip().lower()
    if normalized == "free":
        raise ValueError(
            "Free plan is prohibited; allowed paid plans are starter, professional, enterprise."
        )
    try:
        return PlanCode(normalized)
    except ValueError as exc:
        raise ValueError(
            f"Unknown plan_code '{raw}'. Allowed paid plans are starter, professional, enterprise."
        ) from exc


def validate_override_value(feature_key: str, value: Any) -> bool | int | None:
    """Validate an entitlement override value against the typed feature catalog."""
    if feature_key not in ALL_FEATURE_KEYS:
        raise ValueError(f"Unknown entitlement feature_key '{feature_key}'.")
    if feature_key in QUOTA_FEATURE_KEYS:
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(
                f"Override for quota '{feature_key}' must be a non-negative integer or null."
            )
        return value
    if not isinstance(value, bool):
        raise ValueError(f"Override for feature flag '{feature_key}' must be a boolean.")
    return value


def _reject_free_tier_in_raw_payload(payload: Any) -> None:
    """Fail fast with a clear message if raw JSON introduces a 'free' tier anywhere."""
    if not isinstance(payload, dict):
        raise EntitlementConfigError("Entitlement config root must be a JSON object.")
    plans = payload.get("plans")
    if isinstance(plans, dict):
        for key in plans.keys():
            if isinstance(key, str) and key.strip().lower() == "free":
                raise EntitlementConfigError(
                    "Free plan is prohibited in entitlement config; allowed paid plans are "
                    "starter, professional, enterprise."
                )
    trial_defaults = payload.get("trial_defaults")
    if isinstance(trial_defaults, dict):
        default_plan = trial_defaults.get("default_plan_code")
        if isinstance(default_plan, str) and default_plan.strip().lower() == "free":
            raise EntitlementConfigError(
                "Free plan is prohibited as trial_defaults.default_plan_code."
            )


def load_entitlement_config(settings: Settings | None = None) -> EntitlementConfig:
    """Load and validate entitlement configuration.

    Precedence:
      1. ``settings.palate_entitlements_json`` (inline JSON)
      2. ``settings.palate_entitlements_config_path`` (alternate file path)
      3. Versioned default ``backend/app/config/plan_entitlements.json``
    """
    cfg = settings or get_settings()
    inline_json = (cfg.palate_entitlements_json or "").strip()
    override_path = (cfg.palate_entitlements_config_path or "").strip()

    try:
        if inline_json:
            raw = json.loads(inline_json)
            source = "PALATE_ENTITLEMENTS_JSON"
        elif override_path:
            path = Path(override_path)
            raw = json.loads(path.read_text(encoding="utf-8"))
            source = f"PALATE_ENTITLEMENTS_CONFIG_PATH ({path})"
        else:
            raw = json.loads(DEFAULT_ENTITLEMENTS_PATH.read_text(encoding="utf-8"))
            source = str(DEFAULT_ENTITLEMENTS_PATH)
    except EntitlementConfigError:
        raise
    except (OSError, json.JSONDecodeError) as exc:
        raise EntitlementConfigError(f"Failed to load entitlement config: {exc}") from exc

    _reject_free_tier_in_raw_payload(raw)

    try:
        return EntitlementConfig.model_validate(raw)
    except ValidationError as exc:
        raise EntitlementConfigError(f"Invalid entitlement config from {source}: {exc}") from exc
