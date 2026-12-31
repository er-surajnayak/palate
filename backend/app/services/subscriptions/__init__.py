"""Slice A1 SaaS subscription plans, entitlements config, pure resolver, and credit metering helpers."""

from backend.app.services.subscriptions.config import (
    ALL_FEATURE_KEYS,
    BOOLEAN_FEATURE_KEYS,
    DEFAULT_ENTITLEMENTS_PATH,
    QUOTA_FEATURE_KEYS,
    AgentActionWeights,
    CreditConversionRates,
    CreditMeteringConfig,
    EntitlementConfig,
    EntitlementConfigError,
    EntitlementErrorCode,
    EntitlementValues,
    PlanCode,
    PlanDefinition,
    PricingStatus,
    SubscriptionStatus,
    TrialDefaults,
    load_entitlement_config,
    parse_plan_code,
    validate_override_value,
)
from backend.app.services.subscriptions.credits import (
    CreditBudgetDecision,
    CreditDecisionOutcome,
    MeteredCreditsResult,
    UsageUnits,
    evaluate_credit_budget,
    meter_usage,
    usage_from_intelligence_telemetry,
)
from backend.app.services.subscriptions.ledger import (
    AccountCreditBalance,
    AiUsageLedgerRepository,
    ChargeReason,
    LedgerActionType,
    LedgerFeature,
    UsageRecordResult,
    calculate_ledger_charge,
    compute_period_key,
    compute_remaining_credits,
)
from backend.app.services.subscriptions.resolver import (
    EntitlementDeniedError,
    ResolvedEntitlements,
    ResolvedOverride,
    RestaurantEntitlementProjection,
    assert_feature_entitled,
    assert_quota_available,
    is_status_entitled_for_writes,
    project_restaurant_entitlements,
    resolve_effective_status,
    resolve_entitlements,
    status_denial_code,
)

_SERVICE_EXPORTS = frozenset(
    {
        "SubscriptionConflictError",
        "SubscriptionError",
        "SubscriptionForbiddenError",
        "SubscriptionMissingError",
        "backfill_subscriptions_for_existing_restaurants",
        "change_subscription_plan",
        "count_subscription_restaurants",
        "create_restaurant_under_subscription",
        "ensure_owner_subscription",
        "get_owner_subscription",
        "list_active_overrides",
        "lock_subscription_and_check_restaurant_capacity",
        "resolve_restaurant_entitlements",
        "set_entitlement_override",
        "unarchive_restaurant_under_subscription",
    }
)


_DEPENDENCY_EXPORTS = frozenset(
    {
        "AccountEntitlementContext",
    "AgentActionWeights",
        "EntitlementContext",
        "enforce_public_restaurant_entitlement",
        "get_entitlement_config",
        "require_account_entitlement",
        "require_entitlement",
        "resolve_restaurant_subscription_or_fail_closed",
        "set_rls_guc",
    }
)


def __getattr__(name: str):
    if name in _SERVICE_EXPORTS:
        from backend.app.services.subscriptions import service as _service

        return getattr(_service, name)
    if name in _DEPENDENCY_EXPORTS:
        from backend.app.services.subscriptions import dependencies as _dependencies

        return getattr(_dependencies, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "ALL_FEATURE_KEYS",
    "BOOLEAN_FEATURE_KEYS",
    "DEFAULT_ENTITLEMENTS_PATH",
    "QUOTA_FEATURE_KEYS",
    "AccountCreditBalance",
    "AccountEntitlementContext",
    "AgentActionWeights",
    "AiUsageLedgerRepository",
    "ChargeReason",
    "CreditBudgetDecision",
    "CreditConversionRates",
    "CreditDecisionOutcome",
    "CreditMeteringConfig",
    "EntitlementConfig",
    "EntitlementConfigError",
    "EntitlementContext",
    "EntitlementDeniedError",
    "EntitlementErrorCode",
    "EntitlementValues",
    "LedgerActionType",
    "LedgerFeature",
    "MeteredCreditsResult",
    "PlanCode",
    "PlanDefinition",
    "PricingStatus",
    "ResolvedEntitlements",
    "ResolvedOverride",
    "RestaurantEntitlementProjection",
    "SubscriptionConflictError",
    "SubscriptionError",
    "SubscriptionForbiddenError",
    "SubscriptionMissingError",
    "SubscriptionStatus",
    "TrialDefaults",
    "UsageRecordResult",
    "UsageUnits",
    "assert_feature_entitled",
    "assert_quota_available",
    "backfill_subscriptions_for_existing_restaurants",
    "calculate_ledger_charge",
    "change_subscription_plan",
    "compute_period_key",
    "compute_remaining_credits",
    "count_subscription_restaurants",
    "create_restaurant_under_subscription",
    "enforce_public_restaurant_entitlement",
    "ensure_owner_subscription",
    "evaluate_credit_budget",
    "get_entitlement_config",
    "get_owner_subscription",
    "is_status_entitled_for_writes",
    "list_active_overrides",
    "load_entitlement_config",
    "lock_subscription_and_check_restaurant_capacity",
    "meter_usage",
    "parse_plan_code",
    "project_restaurant_entitlements",
    "require_account_entitlement",
    "require_entitlement",
    "resolve_effective_status",
    "resolve_entitlements",
    "resolve_restaurant_entitlements",
    "resolve_restaurant_subscription_or_fail_closed",
    "set_entitlement_override",
    "set_rls_guc",
    "status_denial_code",
    "unarchive_restaurant_under_subscription",
    "usage_from_intelligence_telemetry",
    "validate_override_value",
]
