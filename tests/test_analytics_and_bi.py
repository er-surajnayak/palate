"""Unit and CI PostgreSQL integration tests for Revenue, Dishes, Tables, Portfolio, Ask Palate, and BI."""

from __future__ import annotations

import os
from types import SimpleNamespace
import uuid

import pytest

from backend.app.services.analytics.ai_insights import (
    BusinessInsightsPayload,
    InsightObservation,
    InsightRecommendation,
    generate_grounded_business_insights,
)
from backend.app.services.analytics.ai_telemetry import (
    estimate_ai_cost_micros,
    scrub_query_for_telemetry,
)
from backend.app.services.analytics.exports import sanitize_csv_cell
from backend.app.services.analytics.timezone_utils import resolve_date_window


def test_scrub_query_removes_pii_and_normalizes():
    cleaned = scrub_query_for_telemetry("  Email me at GUEST@Example.com or call 9876543210  for veg biryani! ")
    assert cleaned is not None
    assert "guest@example.com" not in cleaned
    assert "9876543210" not in cleaned
    assert "[email]" in cleaned
    assert "[redacted]" in cleaned
    assert "veg biryani" in cleaned

    fmt_cleaned = scrub_query_for_telemetry("call +91 98765 43210 or 987-654-3210 card 4111-1111-1111-1111")
    assert fmt_cleaned is not None
    assert "98765" not in fmt_cleaned
    assert "987-654-3210" not in fmt_cleaned
    assert "4111-1111" not in fmt_cleaned
    assert "[redacted]" in fmt_cleaned


def test_estimate_ai_cost_micros_deterministic_and_honest():
    zero_cost, known_zero = estimate_ai_cost_micros("gemini-2.5-flash", 0, 0, 0)
    assert zero_cost == 0 and known_zero is True

    cost, known = estimate_ai_cost_micros("gemini-2.5-flash", 1000, 1000, 0)
    assert known is True
    assert cost == 2800  # (1000*300000 + 1000*2500000)/1e6 = 2800 micros

    unk_cost, unk_known = estimate_ai_cost_micros("custom-unknown-model", 1000, 1000, 0)
    assert unk_known is False
    assert unk_cost == 0


def test_sanitize_csv_cell_prevents_formula_injection():
    assert sanitize_csv_cell("=SUM(A1:A2)") == "'=SUM(A1:A2)"
    assert sanitize_csv_cell("+cmd|' /C calc'!A0") == "'+cmd|' /C calc'!A0"
    assert sanitize_csv_cell("@malicious") == "'@malicious"
    assert sanitize_csv_cell(" =SUM(A1)") == "' =SUM(A1)"
    assert sanitize_csv_cell("\n+cmd") == "'\n+cmd"
    assert sanitize_csv_cell("Masala Dosa") == "Masala Dosa"
    assert sanitize_csv_cell(42) == 42


def test_timezone_window_resolves_local_days():
    win = resolve_date_window("Asia/Kolkata", days=7)
    assert win.tz_name == "Asia/Kolkata"
    assert win.days == 7
    assert win.start_utc < win.end_utc
    assert win.prev_end_utc < win.start_utc


def test_grounded_ai_insights_fallback_and_provider_validation():
    facts = {
        "window_days": 30,
        "currency": "INR",
        "total_orders": 12,
        "gross_billed_minor": 480000,
        "rejected_orders": 1,
        "top_dish_name": "Masala Dosa",
        "costed_items_count": 0,
        "ask_palate_turns": 4,
        "unfulfilled_requests_count": 1,
    }
    fallback = generate_grounded_business_insights(
        restaurant_id=uuid.uuid4(), facts=facts, provider=None
    )
    assert fallback["source"] == "deterministic_fallback"
    assert len(fallback["observations"]) >= 3
    assert any("Add dish ingredient costs" in r["title"] for r in fallback["recommendations"])

    class FakeProvider:
        model_name = "gemini-2.5-flash"

        def generate_structured(self, **_kwargs):
            return SimpleNamespace(
                parsed=BusinessInsightsPayload(
                    summary="Strong week led by Masala Dosa.",
                    observations=[
                        InsightObservation(
                            metric_key="top_dish_name",
                            statement="Masala Dosa was the top seller.",
                            metric_value="Masala Dosa",
                        ),
                        InsightObservation(
                            metric_key="invented_metric_key",
                            statement="Should be filtered out.",
                            metric_value="999999",
                        ),
                    ],
                    recommendations=[
                        InsightRecommendation(
                            title="Add costs for top dishes",
                            rationale="Unlock margin analysis on Masala Dosa.",
                            priority="high",
                            category="menu",
                        )
                    ],
                ),
                input_tokens=120,
                output_tokens=80,
                latency_ms=42.5,
            )

    res = generate_grounded_business_insights(
        restaurant_id=uuid.uuid4(), facts=facts, provider=FakeProvider()
    )
    assert res["source"] == "ai_grounded"
    assert len(res["observations"]) == 1
    assert res["observations"][0]["metric_key"] == "top_dish_name"


def test_export_renderers_csv_xlsx_and_pdf():
    import io
    import openpyxl
    import pymupdf
    from backend.app.services.analytics.exports import _render_csv, _render_pdf, _render_xlsx

    headers = ["Dish", "Orders", "Revenue (INR)"]
    rows = [["Masala Dosa", 10, "Rs. 1,800.00"], ["=SUM(A1:A2)", 2, "Rs. 200.00"]]

    csv_bytes = _render_csv(headers, rows)
    csv_text = csv_bytes.decode("utf-8-sig")
    assert "Masala Dosa" in csv_text
    assert "'=SUM(A1:A2)" in csv_text

    xlsx_bytes = _render_xlsx("Revenue Report", "Spice Courtyard", "2026-12-01 to 2026-12-28", headers, rows)
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes))
    ws = wb.active
    assert ws is not None
    values = [cell for row in ws.iter_rows(values_only=True) for cell in row if cell is not None]
    assert "Masala Dosa" in values
    assert "'=SUM(A1:A2)" in values

    pdf_bytes = _render_pdf("Revenue Report", "Spice Courtyard", "2026-12-01 to 2026-12-28", headers, rows)
    assert pdf_bytes.startswith(b"%PDF")
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    txt = "\n".join(pg.get_text() for pg in doc)
    assert "Masala Dosa" in txt
    assert "Rs. 1,800.00" in txt
    doc.close()


def test_chef_role_blocked_on_analytics_bi_and_receipt_endpoints():
    from fastapi.testclient import TestClient
    from backend.app.api.main import create_app
    from backend.app.auth.dependencies import get_db_session
    from backend.app.auth.password_auth import ChefAuthManager
    from backend.app.core.config import Settings

    secret = "test-chef-jwt-secret-key-at-least-32-bytes"
    chef_mgr = ChefAuthManager(secret=secret)
    app = create_app(
        settings=Settings(palate_env="local", palate_enable_dev_auth=False, palate_chef_jwt_secret=secret),
        token_verifier=chef_mgr,
    )

    from backend.app.db.models import RestaurantMembership, UserProfile

    chef_id = uuid.uuid4()
    rest_id = uuid.uuid4()
    bill_id = uuid.uuid4()
    chef_profile = UserProfile(
        id=chef_id, email="km@example.com", full_name="Chef KM", account_role="chef", is_active=True
    )
    chef_membership = RestaurantMembership(
        id=uuid.uuid4(), restaurant_id=rest_id, user_id=chef_id, role="chef"
    )

    class _DummySession:
        def get(self, model, key):
            if model is UserProfile and key == chef_id:
                return chef_profile
            return None

        def scalar(self, _stmt):
            return chef_membership

        def close(self):
            pass

        def rollback(self):
            pass

        def commit(self):
            pass

    def _override_db():
        yield _DummySession()

    app.dependency_overrides[get_db_session] = _override_db
    client = TestClient(app)

    token = chef_mgr.issue_token(user_id=chef_id, email="km@example.com")["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    assert client.get(f"/api/v1/restaurants/{rest_id}/analytics/revenue", headers=headers).status_code == 403
    assert client.get(f"/api/v1/restaurants/{rest_id}/analytics/menu-engineering", headers=headers).status_code == 403
    assert client.get(f"/api/v1/restaurants/{rest_id}/analytics/export?category=revenue&format=csv", headers=headers).status_code == 403
    assert client.get(f"/api/v1/restaurants/{rest_id}/bills/{bill_id}/receipt.pdf", headers=headers).status_code == 403
    assert client.get("/api/v1/analytics/portfolio", headers=headers).status_code == 403


def test_postgres_integration_analytics_rls_and_rbac():
    db_url = os.getenv("TEST_DATABASE_URL") or os.getenv("DATABASE_URL")
    if not db_url:
        pytest.skip("TEST_DATABASE_URL not configured")
    pytest.importorskip("psycopg")
    from sqlalchemy import create_engine, text

    engine = create_engine(db_url)
    expected = {
        "ai_interaction_events",
        "dish_cost_profiles",
        "scheduled_report_configs",
        "scheduled_report_runs",
    }
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT c.relname, c.relrowsecurity "
                "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = 'public' AND c.relname = ANY(:names)"
            ),
            {"names": list(expected)},
        ).fetchall()
    rls_map = {name: bool(rls) for name, rls in rows}
    assert set(rls_map.keys()) == expected
    assert all(rls_map.values()), f"RLS disabled on: {rls_map}"
    engine.dispose()
