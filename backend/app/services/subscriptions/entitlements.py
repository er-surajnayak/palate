"""Config-driven subscription entitlements and plan-change previews.

Slice D foundation (R143-R147, R150).

This module deliberately contains no prices and no production plan limits.
Callers supply the entitlement configuration, so Suraj can change pricing,
caps, and the feature matrix without those values being hard-coded through
the codebase.  There is no Free plan: a trial is a subscription state that
uses a paid plan's entitlements for a bounded period.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Iterable, Mapping


class PlanCode(StrEnum):
    STARTER = "starter"
    PROFESSIONAL = "professional"
    ENTERPRISE = "enterprise"


class SubscriptionState(StrEnum):
    TRIAL = "trial"
    ACTIVE = "active"
    PAST_DUE = "past_due"
    CANCELLED = "cancelled"


class SubscriptionValidationError(ValueError):
    """Raised when subscription configuration or a plan change is invalid."""


def parse_plan_code(value: str | PlanCode) -> PlanCode:
    """Return a supported plan code, rejecting a Free tier explicitly."""

    if isinstance(value, PlanCode):
        return value
    normalized = value.strip().lower()
    if normalized == "free":
        raise SubscriptionValidationError(
            "Palate does not have a free plan; use a trial state instead"
        )
    try:
        return PlanCode(normalized)
    except ValueError as exc:
        raise SubscriptionValidationError(f"Unsupported plan code: {value!r}") from exc


@dataclass(frozen=True)
class PlanEntitlements:
    """Entitlements supplied by configuration for one paid plan.

    ``None`` means the configured plan is uncapped/custom for that resource.
    It does not imply a price or a production limit.
    """

    plan: PlanCode
    included_tables: int | None
    included_outlets: int | None
    features: frozenset[str] = field(default_factory=frozenset)
    commission_bps: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "plan", parse_plan_code(self.plan))
        for name, value in (
            ("included_tables", self.included_tables),
            ("included_outlets", self.included_outlets),
            ("commission_bps", self.commission_bps),
        ):
            if value is not None and value < 0:
                raise SubscriptionValidationError(f"{name} cannot be negative")
        object.__setattr__(
            self,
            "features",
            frozenset(feature.strip() for feature in self.features if feature.strip()),
        )


@dataclass(frozen=True)
class AddOnEntitlements:
    """Manually activated add-on quantities (R150).

    Add-ons extend configured entitlements; they never delete or hide the
    underlying restaurant resources when they expire or are removed.
    """

    extra_tables: int = 0
    extra_outlets: int = 0
    features: frozenset[str] = field(default_factory=frozenset)

    def __post_init__(self) -> None:
        if self.extra_tables < 0 or self.extra_outlets < 0:
            raise SubscriptionValidationError("Add-on quantities cannot be negative")
        object.__setattr__(
            self,
            "features",
            frozenset(feature.strip() for feature in self.features if feature.strip()),
        )


@dataclass(frozen=True)
class ResourceExcess:
    resource: str
    used: int
    allowance: int | None
    excess: int
    excess_ids: tuple[str, ...] = ()

    @property
    def requires_resolution(self) -> bool:
        return self.excess > 0


@dataclass(frozen=True)
class PlanChangePreview:
    current_plan: PlanCode
    target_plan: PlanCode
    state: SubscriptionState
    tables: ResourceExcess
    outlets: ResourceExcess
    gained_features: frozenset[str]
    lost_features: frozenset[str]

    @property
    def requires_excess_resolution(self) -> bool:
        return self.tables.requires_resolution or self.outlets.requires_resolution

    @property
    def is_downgrade(self) -> bool:
        order = (PlanCode.STARTER, PlanCode.PROFESSIONAL, PlanCode.ENTERPRISE)
        return order.index(self.target_plan) < order.index(self.current_plan)


def _resource_excess(
    resource: str,
    used_ids: tuple[str, ...],
    included: int | None,
    add_on_quantity: int,
) -> ResourceExcess:
    used = len(used_ids)
    if included is None:
        return ResourceExcess(resource=resource, used=used, allowance=None, excess=0)
    allowance = included + add_on_quantity
    excess = max(0, used - allowance)
    # Preserve caller ordering (for tables this should be the owner's chosen
    # order).  Excess resources are reported, never deleted or archived here.
    excess_ids = used_ids[allowance:] if excess else ()
    return ResourceExcess(
        resource=resource,
        used=used,
        allowance=allowance,
        excess=excess,
        excess_ids=excess_ids,
    )


def preview_plan_change(
    *,
    current: PlanEntitlements,
    target: PlanEntitlements,
    state: SubscriptionState = SubscriptionState.ACTIVE,
    table_ids: Iterable[str] = (),
    outlet_ids: Iterable[str] = (),
    add_ons: AddOnEntitlements | None = None,
) -> PlanChangePreview:
    """Preview an upgrade/downgrade without mutating restaurant resources.

    The preview makes excess explicit and reversible: callers can ask the
    owner to choose which excess tables/outlets to keep active, buy an
    add-on, or stay on the current plan.  This function never deletes,
    archives, or silently disables anything.
    """

    add_ons = add_ons or AddOnEntitlements()
    table_id_tuple = tuple(str(table_id) for table_id in table_ids)
    outlet_id_tuple = tuple(str(outlet_id) for outlet_id in outlet_ids)
    if len(set(table_id_tuple)) != len(table_id_tuple):
        raise SubscriptionValidationError("table_ids must be unique")
    if len(set(outlet_id_tuple)) != len(outlet_id_tuple):
        raise SubscriptionValidationError("outlet_ids must be unique")

    current_features = current.features | add_ons.features
    target_features = target.features | add_ons.features
    return PlanChangePreview(
        current_plan=current.plan,
        target_plan=target.plan,
        state=state,
        tables=_resource_excess(
            "tables", table_id_tuple, target.included_tables, add_ons.extra_tables
        ),
        outlets=_resource_excess(
            "outlets", outlet_id_tuple, target.included_outlets, add_ons.extra_outlets
        ),
        gained_features=frozenset(target_features - current_features),
        lost_features=frozenset(current_features - target_features),
    )


def entitlements_for(
    plan: str | PlanCode,
    configuration: Mapping[PlanCode, PlanEntitlements],
) -> PlanEntitlements:
    """Look up configured entitlements without falling back to a Free plan."""

    code = parse_plan_code(plan)
    try:
        return configuration[code]
    except KeyError as exc:
        raise SubscriptionValidationError(
            f"No entitlement configuration for plan {code.value!r}"
        ) from exc
