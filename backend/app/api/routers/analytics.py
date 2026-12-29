"""Revenue, dish, table, portfolio, Ask Palate AI telemetry, and BI API endpoints.

Strict RBAC:
- OWNER & MANAGER: full restaurant analytics, BI, dish costing, exports, and scheduled reports.
- Portfolio endpoint: authenticated non-chef user, strictly filtered to OWNER/MANAGER memberships.
- STAFF & CHEF (Kitchen Manager): blocked with HTTP 403 on all restaurant analytics/BI endpoints.
"""

from __future__ import annotations

from typing import Literal
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import (
    AuthenticatedUser,
    RestaurantAccessContext,
    RestaurantRole,
    get_db_session,
    require_non_chef_user,
    require_restaurant_role,
)
from backend.app.db.models import Restaurant
from backend.app.services.analytics import (
    compute_demand_forecast,
    create_scheduled_report,
    delete_dish_cost,
    delete_scheduled_report,
    execute_scheduled_report_run,
    generate_analytics_export,
    generate_grounded_business_insights,
    get_ask_palate_analytics,
    get_dish_analytics,
    get_menu_engineering,
    get_portfolio_analytics,
    get_revenue_analytics,
    get_table_analytics,
    list_dish_costs,
    list_scheduled_reports,
    resolve_date_window,
    update_scheduled_report,
    upsert_dish_cost,
)
from backend.app.services.intelligence.provider import resolve_intelligence_provider

router = APIRouter(tags=["analytics"])


def _get_restaurant_or_404(session: Session, restaurant_id: uuid.UUID) -> Restaurant:
    rest = session.get(Restaurant, restaurant_id)
    if rest is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Restaurant not found.")
    return rest


def _resolve_window_or_400(
    tz_name: str | None,
    *,
    days: int = 30,
    date_from: str | None = None,
    date_to: str | None = None,
):
    try:
        return resolve_date_window(tz_name, days=days, date_from=date_from, date_to=date_to)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid date parameter: {exc}",
        ) from exc


# --- Schemas ---


class DishCostUpsertRequest(BaseModel):
    item_name: str = Field(..., min_length=1, max_length=255)
    ingredient_cost_minor: int = Field(..., ge=0)
    notes: str | None = Field(default=None, max_length=500)


class AiInsightsRequest(BaseModel):
    days: int = Field(default=30, ge=1, le=365)
    date_from: str | None = None
    date_to: str | None = None


class ScheduledReportCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=160)
    report_category: Literal["revenue", "items", "tables", "bills"]
    export_format: Literal["csv", "xlsx", "pdf"]
    cadence: Literal["daily", "weekly", "monthly"]
    window_days: int = Field(default=7, ge=1, le=365)
    recipient_label: str | None = Field(default=None, max_length=255)


class ScheduledReportUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    report_category: Literal["revenue", "items", "tables", "bills"] | None = None
    export_format: Literal["csv", "xlsx", "pdf"] | None = None
    cadence: Literal["daily", "weekly", "monthly"] | None = None
    window_days: int | None = Field(default=None, ge=1, le=365)
    recipient_label: str | None = Field(default=None, max_length=255)
    is_active: bool | None = None


# --- Core Analytics ---


@router.get("/restaurants/{restaurant_id}/analytics/revenue")
def read_revenue_analytics(
    restaurant_id: uuid.UUID,
    days: int = Query(default=30, ge=1, le=366),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.MANAGER)),
    session: Session = Depends(get_db_session),
):
    rest = _get_restaurant_or_404(session, access.restaurant_id)
    window = _resolve_window_or_400(rest.timezone, days=days, date_from=date_from, date_to=date_to)
    return get_revenue_analytics(
        session,
        restaurant_id=rest.id,
        currency=rest.currency or "INR",
        window=window,
    )


@router.get("/restaurants/{restaurant_id}/analytics/dishes")
def read_dish_analytics(
    restaurant_id: uuid.UUID,
    days: int = Query(default=30, ge=1, le=366),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.MANAGER)),
    session: Session = Depends(get_db_session),
):
    rest = _get_restaurant_or_404(session, access.restaurant_id)
    window = _resolve_window_or_400(rest.timezone, days=days, date_from=date_from, date_to=date_to)
    return get_dish_analytics(
        session,
        restaurant_id=rest.id,
        currency=rest.currency or "INR",
        window=window,
        limit=limit,
        offset=offset,
    )


@router.get("/restaurants/{restaurant_id}/analytics/tables")
def read_table_analytics(
    restaurant_id: uuid.UUID,
    days: int = Query(default=30, ge=1, le=366),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.MANAGER)),
    session: Session = Depends(get_db_session),
):
    rest = _get_restaurant_or_404(session, access.restaurant_id)
    window = _resolve_window_or_400(rest.timezone, days=days, date_from=date_from, date_to=date_to)
    return get_table_analytics(
        session,
        restaurant_id=rest.id,
        currency=rest.currency or "INR",
        window=window,
    )


@router.get("/analytics/portfolio")
def read_portfolio_analytics(
    days: int = Query(default=30, ge=1, le=366),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    user: AuthenticatedUser = Depends(require_non_chef_user),
    session: Session = Depends(get_db_session),
):
    try:
        return get_portfolio_analytics(
            session, user_id=user.user_id, days=days, date_from=date_from, date_to=date_to
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid date parameter: {exc}",
        ) from exc


# --- Ask Palate AI Analytics ---


@router.get("/restaurants/{restaurant_id}/analytics/ask-palate")
def read_ask_palate_analytics(
    restaurant_id: uuid.UUID,
    days: int = Query(default=30, ge=1, le=366),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.MANAGER)),
    session: Session = Depends(get_db_session),
):
    rest = _get_restaurant_or_404(session, access.restaurant_id)
    window = _resolve_window_or_400(rest.timezone, days=days, date_from=date_from, date_to=date_to)
    return get_ask_palate_analytics(session, restaurant_id=rest.id, window=window)


# --- Dish Costing & Menu Engineering ---


@router.get("/restaurants/{restaurant_id}/analytics/dish-costs")
def read_dish_costs(
    restaurant_id: uuid.UUID,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.MANAGER)),
    session: Session = Depends(get_db_session),
):
    return list_dish_costs(session, restaurant_id=access.restaurant_id)


@router.put("/restaurants/{restaurant_id}/analytics/dish-costs/{item_id}")
def save_dish_cost(
    restaurant_id: uuid.UUID,
    item_id: str,
    body: DishCostUpsertRequest,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.MANAGER)),
    session: Session = Depends(get_db_session),
):
    rest = _get_restaurant_or_404(session, access.restaurant_id)
    try:
        return upsert_dish_cost(
            session,
            restaurant_id=rest.id,
            item_id=item_id,
            item_name=body.item_name,
            ingredient_cost_minor=body.ingredient_cost_minor,
            currency=rest.currency or "INR",
            notes=body.notes,
            actor_email=access.user.email,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.delete("/restaurants/{restaurant_id}/analytics/dish-costs/{item_id}")
def remove_dish_cost(
    restaurant_id: uuid.UUID,
    item_id: str,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.MANAGER)),
    session: Session = Depends(get_db_session),
):
    deleted = delete_dish_cost(session, restaurant_id=access.restaurant_id, item_id=item_id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dish cost profile not found.")
    return {"status": "deleted", "item_id": item_id}


@router.get("/restaurants/{restaurant_id}/analytics/menu-engineering")
def read_menu_engineering(
    restaurant_id: uuid.UUID,
    days: int = Query(default=30, ge=1, le=366),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.MANAGER)),
    session: Session = Depends(get_db_session),
):
    rest = _get_restaurant_or_404(session, access.restaurant_id)
    window = _resolve_window_or_400(rest.timezone, days=days, date_from=date_from, date_to=date_to)
    return get_menu_engineering(
        session,
        restaurant_id=rest.id,
        currency=rest.currency or "INR",
        window=window,
    )


# --- Demand Forecasting ---


@router.get("/restaurants/{restaurant_id}/analytics/forecast")
def read_demand_forecast(
    restaurant_id: uuid.UUID,
    horizon_days: int = Query(default=7, ge=1, le=14),
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.MANAGER)),
    session: Session = Depends(get_db_session),
):
    rest = _get_restaurant_or_404(session, access.restaurant_id)
    return compute_demand_forecast(
        session,
        restaurant_id=rest.id,
        currency=rest.currency or "INR",
        tz_name=rest.timezone,
        horizon_days=horizon_days,
    )


# --- Grounded AI Business Insights ---


@router.post("/restaurants/{restaurant_id}/analytics/ai-insights")
def create_ai_business_insights(
    restaurant_id: uuid.UUID,
    body: AiInsightsRequest,
    request: Request,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.MANAGER)),
    session: Session = Depends(get_db_session),
):
    limiter = getattr(request.app.state, "insights_rate_limiter", None)
    if limiter is not None:
        limiter.check(f"bi_insights:{access.restaurant_id}")

    rest = _get_restaurant_or_404(session, access.restaurant_id)
    window = _resolve_window_or_400(rest.timezone, days=body.days, date_from=body.date_from, date_to=body.date_to)
    rev = get_revenue_analytics(session, restaurant_id=rest.id, currency=rest.currency or "INR", window=window)
    dishes = get_dish_analytics(session, restaurant_id=rest.id, currency=rest.currency or "INR", window=window, limit=5)
    eng = get_menu_engineering(session, restaurant_id=rest.id, currency=rest.currency or "INR", window=window)
    ai_stats = get_ask_palate_analytics(session, restaurant_id=rest.id, window=window)

    facts = {
        "window_days": window.days,
        "currency": rest.currency or "INR",
        "total_orders": rev["total_orders"],
        "completed_orders": rev["completed_orders"],
        "rejected_orders": rev["rejected_orders"],
        "order_value_minor": rev["order_value_minor"],
        "gross_billed_minor": rev["gross_billed_minor"],
        "net_billed_minor": rev["net_billed_minor"],
        "average_order_value_minor": rev["average_order_value_minor"],
        "revenue_growth_bps": rev["revenue_growth_bps"],
        "top_dish_name": dishes["best_selling"][0]["item_name"] if dishes["best_selling"] else None,
        "top_dish_revenue_minor": dishes["best_selling"][0]["revenue_minor"] if dishes["best_selling"] else 0,
        "total_rejected_dish_qty": dishes["total_rejected_quantity"],
        "costed_items_count": eng["costed_items_count"],
        "ask_palate_turns": ai_stats["conversation_turns"],
        "ask_palate_conversions": ai_stats["order_conversions"],
        "unfulfilled_requests_count": ai_stats["unfulfilled_requests_count"],
    }
    provider = resolve_intelligence_provider(request)
    return generate_grounded_business_insights(
        restaurant_id=rest.id,
        facts=facts,
        provider=provider,
    )


# --- Downloadable Exports ---


@router.get("/restaurants/{restaurant_id}/analytics/export")
def export_analytics_report(
    restaurant_id: uuid.UUID,
    category: Literal["revenue", "items", "tables", "bills"] = Query(default="revenue"),
    export_format: Literal["csv", "xlsx", "pdf"] = Query(default="csv", alias="format"),
    days: int = Query(default=30, ge=1, le=366),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.MANAGER)),
    session: Session = Depends(get_db_session),
):
    rest = _get_restaurant_or_404(session, access.restaurant_id)
    window = _resolve_window_or_400(rest.timezone, days=days, date_from=date_from, date_to=date_to)
    content, media_type, filename, _row_count = generate_analytics_export(
        session,
        restaurant=rest,
        category=category,
        fmt=export_format,
        window=window,
    )
    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
        },
    )


# --- Scheduled Reports ---


@router.get("/restaurants/{restaurant_id}/analytics/scheduled-reports")
def get_scheduled_reports(
    restaurant_id: uuid.UUID,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.MANAGER)),
    session: Session = Depends(get_db_session),
):
    return list_scheduled_reports(session, restaurant_id=access.restaurant_id)


@router.post(
    "/restaurants/{restaurant_id}/analytics/scheduled-reports",
    status_code=status.HTTP_201_CREATED,
)
def add_scheduled_report(
    restaurant_id: uuid.UUID,
    body: ScheduledReportCreateRequest,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.MANAGER)),
    session: Session = Depends(get_db_session),
):
    rest = _get_restaurant_or_404(session, access.restaurant_id)
    return create_scheduled_report(
        session,
        restaurant_id=rest.id,
        name=body.name,
        report_category=body.report_category,
        export_format=body.export_format,
        cadence=body.cadence,
        window_days=body.window_days,
        timezone_name=rest.timezone or "Asia/Kolkata",
        recipient_label=body.recipient_label,
        actor_email=access.user.email,
    )


@router.patch("/restaurants/{restaurant_id}/analytics/scheduled-reports/{config_id}")
def edit_scheduled_report(
    restaurant_id: uuid.UUID,
    config_id: uuid.UUID,
    body: ScheduledReportUpdateRequest,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.MANAGER)),
    session: Session = Depends(get_db_session),
):
    res = update_scheduled_report(
        session,
        restaurant_id=access.restaurant_id,
        config_id=config_id,
        updates=body.model_dump(exclude_unset=True),
    )
    if res is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scheduled report not found.")
    return res


@router.delete("/restaurants/{restaurant_id}/analytics/scheduled-reports/{config_id}")
def remove_scheduled_report(
    restaurant_id: uuid.UUID,
    config_id: uuid.UUID,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.MANAGER)),
    session: Session = Depends(get_db_session),
):
    ok = delete_scheduled_report(session, restaurant_id=access.restaurant_id, config_id=config_id)
    if not ok:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scheduled report not found.")
    return {"status": "deleted", "config_id": str(config_id)}


@router.post("/restaurants/{restaurant_id}/analytics/scheduled-reports/{config_id}/run-now")
def trigger_scheduled_report(
    restaurant_id: uuid.UUID,
    config_id: uuid.UUID,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.MANAGER)),
    session: Session = Depends(get_db_session),
):
    rest = _get_restaurant_or_404(session, access.restaurant_id)
    run = execute_scheduled_report_run(session, restaurant=rest, config_id=config_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scheduled report not found.")
    return run
