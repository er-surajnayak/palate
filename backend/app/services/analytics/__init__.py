"""Revenue, dish, table, portfolio, Ask Palate telemetry, and BI analytics services."""

from backend.app.services.analytics.ai_insights import generate_grounded_business_insights
from backend.app.services.analytics.ai_telemetry import (
    estimate_ai_cost_micros,
    get_ask_palate_analytics,
    record_ai_event,
    scrub_query_for_telemetry,
)
from backend.app.services.analytics.bi_service import (
    delete_dish_cost,
    get_menu_engineering,
    list_dish_costs,
    upsert_dish_cost,
)
from backend.app.services.analytics.dishes_service import get_dish_analytics
from backend.app.services.analytics.exports import generate_analytics_export, sanitize_csv_cell
from backend.app.services.analytics.forecasting import compute_demand_forecast
from backend.app.services.analytics.portfolio_service import get_portfolio_analytics
from backend.app.services.analytics.revenue_service import get_revenue_analytics
from backend.app.services.analytics.scheduled_reports import (
    create_scheduled_report,
    delete_scheduled_report,
    execute_scheduled_report_run,
    list_scheduled_reports,
    update_scheduled_report,
)
from backend.app.services.analytics.tables_service import get_table_analytics
from backend.app.services.analytics.timezone_utils import DateWindow, resolve_date_window, resolve_restaurant_tz

__all__ = [
    "DateWindow",
    "compute_demand_forecast",
    "create_scheduled_report",
    "delete_dish_cost",
    "delete_scheduled_report",
    "estimate_ai_cost_micros",
    "execute_scheduled_report_run",
    "generate_analytics_export",
    "generate_grounded_business_insights",
    "get_ask_palate_analytics",
    "get_dish_analytics",
    "get_menu_engineering",
    "get_portfolio_analytics",
    "get_revenue_analytics",
    "get_table_analytics",
    "list_dish_costs",
    "list_scheduled_reports",
    "record_ai_event",
    "resolve_date_window",
    "resolve_restaurant_tz",
    "sanitize_csv_cell",
    "scrub_query_for_telemetry",
    "update_scheduled_report",
    "upsert_dish_cost",
]
