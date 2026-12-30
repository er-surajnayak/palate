"""Permissive Pydantic response models for analytics API routes (extra='allow')."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict


class _FlexModel(BaseModel):
    model_config = ConfigDict(extra="allow")


class RevenueAnalyticsResponse(_FlexModel):
    pass


class DishAnalyticsResponse(_FlexModel):
    pass


class TableAnalyticsResponse(_FlexModel):
    pass


class PortfolioAnalyticsResponse(_FlexModel):
    pass


class AskPalateAnalyticsResponse(_FlexModel):
    pass


class DishCostItemResponse(_FlexModel):
    pass


class DishCostsListResponse(_FlexModel):
    pass


class DishCostDeleteResponse(_FlexModel):
    deleted: bool | None = None


class MenuEngineeringResponse(_FlexModel):
    pass


class ForecastAnalyticsResponse(_FlexModel):
    pass


class AiInsightsResponse(_FlexModel):
    pass


class ScheduledReportConfigResponse(_FlexModel):
    id: str | None = None
    restaurant_id: str | None = None
    name: str | None = None
    report_category: str | None = None
    export_format: str | None = None
    cadence: str | None = None
    window_days: int | None = None
    timezone: str | None = None
    delivery_mode: str | None = None
    recipient_label: str | None = None
    is_active: bool | None = None
    last_run_at: str | None = None
    next_run_at: str | None = None
    created_by: str | None = None
    created_at: str | None = None
    recent_runs: list[dict[str, Any]] | None = None


class ScheduledReportsListResponse(_FlexModel):
    pass


class ScheduledReportDeleteResponse(_FlexModel):
    deleted: bool | None = None


class ScheduledReportRunResponse(_FlexModel):
    id: str | None = None
    config_id: str | None = None
    status: str | None = None
    report_category: str | None = None
    export_format: str | None = None
    row_count: int | None = None
    summary_payload: dict[str, Any] | None = None
    error_message: str | None = None
    started_at: str | None = None
    completed_at: str | None = None
