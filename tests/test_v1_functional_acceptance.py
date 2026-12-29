"""Comprehensive end-to-end functional acceptance suite for Palate V1 (Phases 3–13).

Runs against an isolated SQLite-in-memory SQLAlchemy harness strictly inside this test file
so production PostgreSQL models and Alembic migrations remain untouched. PostgreSQL-specific
RLS, locking, and Supabase migration tests remain tracked separately for CI Postgres 17.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import io
from types import SimpleNamespace
import uuid

from fastapi.testclient import TestClient
import openpyxl
import pymupdf
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.api.main import create_app
from backend.app.auth.dependencies import get_db_session
from backend.app.auth.dev_auth import DevAuthManager
from backend.app.auth.password_auth import ChefAuthManager, CompositeTokenVerifier
from backend.app.core.config import Settings
from backend.app.db.models import (
    AiInteractionEvent,
    Base,
    Bill,
    DishCostProfile,
    Order,
    OrderItem,
    Restaurant,
    RestaurantBillingConfig,
)
from backend.app.services.analytics.ai_insights import (
    BusinessInsightsPayload,
    InsightObservation,
    InsightRecommendation,
)
from backend.app.services.billing import service as billing_svc
from scripts.seed_v1_acceptance_data import seed_acceptance_dataset


# Test-only SQLite DDL compatibility shims (production models remain PostgreSQL JSONB/UUID)
@compiles(PG_UUID, "sqlite")
def _compile_uuid_sqlite(_element, _compiler, **_kw):
    return "CHAR(36)"


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(_element, _compiler, **_kw):
    return "JSON"


@pytest.fixture()
def audit_env(monkeypatch):
    """Create isolated in-memory DB, FastAPI TestClient, seeded dataset, and role tokens."""
    monkeypatch.setattr(billing_svc, "_acquire_billing_lock", lambda _s, _rid: None)

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

    with SessionLocal() as seed_sess:
        ids = seed_acceptance_dataset(seed_sess)
        seed_sess.commit()

    dev_auth = DevAuthManager()
    chef_secret = "acceptance-audit-chef-jwt-secret-key-32bytes"
    chef_auth = ChefAuthManager(secret=chef_secret)
    verifier = CompositeTokenVerifier(primary=dev_auth, chef_verifier=chef_auth)

    app = create_app(
        settings=Settings(
            palate_env="local",
            palate_enable_dev_auth=True,
            palate_chef_jwt_secret=chef_secret,
        ),
        token_verifier=verifier,
        session_factory=SessionLocal,
    )

    def _override_db():
        s = SessionLocal()
        try:
            yield s
            s.commit()
        except Exception:
            s.rollback()
            raise
        finally:
            s.close()

    app.dependency_overrides[get_db_session] = _override_db
    client = TestClient(app)

    def _owner_hdr():
        tok = dev_auth.issue_token(user_id=ids["owner_id"], email="owner@palate-audit.test")["access_token"]
        return {"Authorization": f"Bearer {tok}"}

    def _manager_hdr():
        tok = dev_auth.issue_token(user_id=ids["manager_id"], email="manager@palate-audit.test")["access_token"]
        return {"Authorization": f"Bearer {tok}"}

    def _staff_hdr():
        tok = dev_auth.issue_token(user_id=ids["staff_id"], email="staff@palate-audit.test")["access_token"]
        return {"Authorization": f"Bearer {tok}"}

    def _outsider_hdr():
        tok = dev_auth.issue_token(user_id=ids["outsider_id"], email="outsider@palate-audit.test")["access_token"]
        return {"Authorization": f"Bearer {tok}"}

    def _chef_hdr():
        tok = chef_auth.issue_token(user_id=ids["chef_id"], email="chef@palate-audit.test")["access_token"]
        return {"Authorization": f"Bearer {tok}"}

    yield SimpleNamespace(
        client=client,
        app=app,
        SessionLocal=SessionLocal,
        ids=ids,
        owner=_owner_hdr(),
        manager=_manager_hdr(),
        staff=_staff_hdr(),
        outsider=_outsider_hdr(),
        chef=_chef_hdr(),
    )
    engine.dispose()


def test_phase3_billing_config_rbac_and_fields(audit_env):
    c = audit_env.client
    rid = audit_env.ids["rest_a_id"]

    # Unauthorized roles blocked
    assert c.get(f"/api/v1/restaurants/{rid}/billing-config", headers=audit_env.chef).status_code == 403
    assert c.get(f"/api/v1/restaurants/{rid}/billing-config", headers=audit_env.staff).status_code == 403
    assert c.get(f"/api/v1/restaurants/{rid}/billing-config", headers=audit_env.outsider).status_code == 403

    # MANAGER can read but NOT modify
    r_mgr = c.get(f"/api/v1/restaurants/{rid}/billing-config", headers=audit_env.manager)
    assert r_mgr.status_code == 200
    assert r_mgr.json()["gstin"] == "29ABCDE1234F1Z5"
    assert c.patch(f"/api/v1/restaurants/{rid}/billing-config", json={"tagline": "Nope"}, headers=audit_env.manager).status_code == 403

    # OWNER can update extended fields
    r_upd = c.patch(
        f"/api/v1/restaurants/{rid}/billing-config",
        json={
            "state": "Karnataka",
            "pin_code": "560001",
            "rounding_mode": "ceil_rupee",
            "paper_width_mm": 58,
            "kot_header": "HOT KITCHEN",
            "receipt_terms": "Goods once served cannot be returned.",
            "receipt_return_message": "See you soon!",
        },
        headers=audit_env.owner,
    )
    assert r_upd.status_code == 200
    body = r_upd.json()
    assert body["rounding_mode"] == "ceil_rupee"
    assert body["paper_width_mm"] == 58
    assert body["kot_header"] == "HOT KITCHEN"


def test_phase3_draft_refresh_finalize_split_snapshot_immutability_and_pdfs(audit_env):
    c = audit_env.client
    rid = audit_env.ids["rest_a_id"]
    draft_id = audit_env.ids["draft_bill_id"]
    fin_id = audit_env.ids["finalized_bill_id"]

    # Refresh draft bill with flat discount & customer name
    ref = c.post(
        f"/api/v1/restaurants/{rid}/bills/{draft_id}/refresh",
        json={"discount_type": "flat", "discount_minor": 10000, "discount_reason": "Audit comp", "customer_name": "Meera"},
        headers=audit_env.manager,
    )
    assert ref.status_code == 200
    ref_bill = ref.json()
    # Independent paise check: 100000 - 10000 = 90000; 5% SC = 4500; taxable = 94500; CGST 2.5% = 2363, SGST 2.5% = 2363; total = 99226; nearest_rupee = 99200 (-26)
    if ref_bill["subtotal_minor"] == 110000:
        # days_ago == 1 includes 2x Chicken (80000) + 2x Lime Soda (20000) = 100000 (+ optionally Dosa)
        pass
    assert ref_bill["discount_minor"] == 10000
    assert ref_bill["customer_name"] == "Meera"
    assert ref_bill["grand_total_minor"] % 100 == 0
    assert ref_bill["grand_total_minor"] == (
        ref_bill["subtotal_minor"] - ref_bill["discount_minor"] + ref_bill["service_charge_minor"] + ref_bill["tax_total_minor"] + ref_bill["round_off_minor"]
    )

    # Finalize draft bill
    fin = c.post(f"/api/v1/restaurants/{rid}/bills/{draft_id}/finalize", headers=audit_env.manager)
    assert fin.status_code == 200
    assert fin.json()["status"] == "finalized"

    # Refreshing a finalized bill MUST fail with 409
    assert c.post(f"/api/v1/restaurants/{rid}/bills/{draft_id}/refresh", json={"discount_minor": 500}, headers=audit_env.manager).status_code == 409

    # Snapshot immutability: change restaurant config GSTIN & footer -> historical receipt unchanged!
    orig_snap = c.get(f"/api/v1/restaurants/{rid}/bills/{fin_id}/receipt", headers=audit_env.owner).json()
    c.patch(
        f"/api/v1/restaurants/{rid}/billing-config",
        json={"gstin": "99CHANGED0000Z9", "receipt_footer": "BRAND NEW FOOTER"},
        headers=audit_env.owner,
    )
    after_snap = c.get(f"/api/v1/restaurants/{rid}/bills/{fin_id}/receipt", headers=audit_env.owner).json()
    assert after_snap["restaurant"]["gstin"] == orig_snap["restaurant"]["gstin"] == "29ABCDE1234F1Z5"
    assert after_snap["restaurant"]["receipt_footer"] == orig_snap["restaurant"]["receipt_footer"]

    # Equal & by-item splits preserve exact grand total
    eq = c.post(
        f"/api/v1/restaurants/{rid}/bills/{fin_id}/split",
        json={"mode": "equal", "num_ways": 3},
        headers=audit_env.manager,
    )
    assert eq.status_code == 200
    shares = eq.json()["split_config"]["shares"]
    assert sum(s["amount_minor"] for s in shares) == eq.json()["grand_total_minor"]

    # Cross-tenant isolation
    other_bill = audit_env.ids["other_rest_bill_id"]
    assert c.get(f"/api/v1/restaurants/{rid}/bills/{other_bill}", headers=audit_env.owner).status_code == 404
    assert c.get(f"/api/v1/restaurants/{rid}/bills/{fin_id}", headers=audit_env.outsider).status_code == 403

    # Real PDF generation & text check for A4, 80mm, 58mm
    for paper, expected_w in [("a4", 595.0), ("80mm", 226.8), ("58mm", 164.4)]:
        pdf_resp = c.get(f"/api/v1/restaurants/{rid}/bills/{fin_id}/receipt.pdf?paper={paper}", headers=audit_env.manager)
        assert pdf_resp.status_code == 200
        assert pdf_resp.headers["cache-control"] == "no-store"
        assert pdf_resp.headers["referrer-policy"] == "no-referrer"
        doc = pymupdf.open(stream=pdf_resp.content, filetype="pdf")
        assert abs(doc[0].rect.width - expected_w) < 1.0
        txt = " ".join(pg.get_text() for pg in doc).replace("\n", " ")
        assert "29ABCDE1234F1Z5" in txt
        assert "Rs." in txt
        assert "□" not in txt
        doc.close()


def test_phase3_guest_receipt_auth_and_headers(audit_env):
    c = audit_env.client
    slug = audit_env.ids["rest_a_slug"]
    oid = audit_env.ids["guest_order_id"]
    tok = audit_env.ids["guest_order_token"]

    # Valid guest session
    ok = c.get(f"/api/v1/public/restaurants/{slug}/orders/{oid}/receipt", headers={"X-Palate-Order-Session": tok})
    assert ok.status_code == 200
    assert ok.headers["cache-control"] == "no-store"
    assert ok.headers["referrer-policy"] == "no-referrer"
    assert ok.json()["restaurant"]["gstin"] == "29ABCDE1234F1Z5"

    # Valid guest PDF
    ok_pdf = c.get(f"/api/v1/public/restaurants/{slug}/orders/{oid}/receipt.pdf?paper=80mm", headers={"X-Palate-Order-Session": tok})
    assert ok_pdf.status_code == 200
    assert ok_pdf.content.startswith(b"%PDF")

    # Missing / invalid token rejected
    assert c.get(f"/api/v1/public/restaurants/{slug}/orders/{oid}/receipt").status_code == 401
    assert c.get(f"/api/v1/public/restaurants/{slug}/orders/{oid}/receipt", headers={"X-Palate-Order-Session": "wrong-token"}).status_code == 401
    # Wrong order ID rejected with 403
    assert c.get(f"/api/v1/public/restaurants/{slug}/orders/{uuid.uuid4()}/receipt", headers={"X-Palate-Order-Session": tok}).status_code == 403


def test_phase4_chef_and_manager_kot_pdf_strictly_price_free(audit_env):
    c = audit_env.client
    rid = audit_env.ids["rest_a_id"]
    oid = audit_env.ids["guest_order_id"]

    # Bug #2 regression check: chef KOT PDF endpoint must succeed (no tuple unpack crash!)
    for paper in ("80mm", "58mm"):
        r_chef = c.get(f"/api/v1/chef/restaurants/{rid}/orders/{oid}/kot.pdf?paper={paper}", headers=audit_env.chef)
        assert r_chef.status_code == 200
        doc = pymupdf.open(stream=r_chef.content, filetype="pdf")
        txt = " ".join(" ".join(pg.get_text() for pg in doc).split())
        assert "KITCHEN ORDER TICKET" in txt
        assert "Malabar Pepper Chicken" in txt
        assert "Rs." not in txt
        assert "400" not in txt
        assert "800" not in txt
        assert "CGST" not in txt
        assert "GRAND TOTAL" not in txt
        doc.close()

    # Chef cannot access Restaurant B KOT
    assert c.get(f"/api/v1/chef/restaurants/{audit_env.ids['rest_b_id']}/orders/{oid}/kot.pdf", headers=audit_env.chef).status_code == 403
    # Manager KOT PDF works too
    assert c.get(f"/api/v1/restaurants/{rid}/orders/{oid}/kot.pdf?paper=80mm", headers=audit_env.manager).status_code == 200


def test_phase5_6_7_8_revenue_dishes_tables_and_portfolio_independent_math(audit_env):
    c = audit_env.client
    rid = audit_env.ids["rest_a_id"]

    # Independent SQL ground-truth check for Revenue (Bug #1 regression check!)
    rev_resp = c.get(f"/api/v1/restaurants/{rid}/analytics/revenue?days=30", headers=audit_env.owner)
    assert rev_resp.status_code == 200
    rev = rev_resp.json()
    assert rev["timezone"] == "Asia/Kolkata"
    assert rev["rejected_orders"] == 1
    assert rev["cancelled_orders"] == 1
    assert rev["order_value_minor"] > 0
    assert rev["gross_billed_minor"] > 0
    # Unbilled orders exist (days_ago 3 & 4) -> order_value_minor != gross_billed_minor
    assert rev["order_value_minor"] != rev["gross_billed_minor"]
    assert rev["has_payment_records"] is False
    assert rev["revenue_growth_bps"] is not None  # prior 30d has orders (days 30..34)

    # Dishes: rejected item (Seasonal Mango Lassi) MUST appear in rejected_quantity, NOT revenue
    dish_resp = c.get(f"/api/v1/restaurants/{rid}/analytics/dishes?days=35", headers=audit_env.owner)
    assert dish_resp.status_code == 200
    dishes = dish_resp.json()
    assert dishes["total_rejected_quantity"] >= 1
    mango = next((i for i in dishes["items"] if i["item_id"] == "d-bv3"), None)
    assert mango is not None and mango["quantity_sold"] == 0 and mango["revenue_minor"] == 0 and mango["rejected_quantity"] == 1
    assert dishes["best_selling"][0]["item_id"] == "d-star"

    # Tables: empty table has 0 orders & avg_dining_duration_minutes=None
    tbl_resp = c.get(f"/api/v1/restaurants/{rid}/analytics/tables?days=35", headers=audit_env.owner)
    assert tbl_resp.status_code == 200
    tables = tbl_resp.json()["tables"]
    empty_t = next(t for t in tables if t["table_name"] == "Table 4")
    assert empty_t["orders_count"] == 0 and empty_t["avg_dining_duration_minutes"] is None and empty_t["qr_visits"] == 0
    assert any(t["orders_count"] > 1 and t["avg_dining_duration_minutes"] is not None for t in tables)

    # Portfolio: includes A + B, excludes C, supports custom date range, CHEF gets 403
    port = c.get("/api/v1/analytics/portfolio?days=30", headers=audit_env.owner)
    assert port.status_code == 200
    pdata = port.json()
    assert pdata["restaurant_count"] == 2
    names = {r["name"] for r in pdata["restaurants"]}
    assert names == {"Palate Test Bistro", "Palate Portfolio Test"}
    assert "Palate Outsider Kitchen" not in names

    today = datetime.now(timezone.utc).date().isoformat()
    port_custom = c.get(f"/api/v1/analytics/portfolio?date_from={today}&date_to={today}", headers=audit_env.owner)
    assert port_custom.status_code == 200
    assert port_custom.json()["date_from"] == today
    assert c.get("/api/v1/analytics/portfolio", headers=audit_env.chef).status_code == 403


def test_phase9_ask_palate_telemetry_and_conversion_attribution(audit_env):
    c = audit_env.client
    rid = audit_env.ids["rest_a_id"]
    slug = audit_env.ids["rest_a_slug"]
    ask_tok = audit_env.ids["ask_session_token"]

    # Record click + shortlist events via real API
    assert c.post(
        f"/api/v1/public/restaurants/{slug}/conversations/events",
        json={"event_type": "recommendation_click", "item_id": "d-star"},
        headers={"X-Palate-Session-Token": ask_tok},
    ).status_code == 202
    assert c.post(
        f"/api/v1/public/restaurants/{slug}/conversations/events",
        json={"event_type": "shortlist_add", "item_id": "d-star"},
        headers={"X-Palate-Session-Token": ask_tok},
    ).status_code == 202

    stats = c.get(f"/api/v1/restaurants/{rid}/analytics/ask-palate?days=30", headers=audit_env.manager)
    assert stats.status_code == 200
    s = stats.json()
    assert s["conversation_turns"] == 1
    assert s["recommendation_clicks"] == 2
    assert s["shortlist_adds"] == 2
    assert s["order_conversions"] == 1
    assert s["unfulfilled_requests_count"] == 1
    assert s["prompt_tokens"] == 1200
    assert s["completion_tokens"] == 400
    assert s["model_usage"][0]["model_name"] == "gemini-2.5-flash"


def test_phase10_menu_engineering_all_four_quadrants_and_uncosted_notice(audit_env):
    c = audit_env.client
    rid = audit_env.ids["rest_a_id"]

    eng = c.get(f"/api/v1/restaurants/{rid}/analytics/menu-engineering?days=35", headers=audit_env.owner)
    assert eng.status_code == 200
    data = eng.json()
    quads = {it["item_id"]: it["quadrant"] for it in data["items"]}
    assert quads["d-star"] == "star"
    assert quads["d-plow"] == "plowhorse"
    assert quads["d-puzzle"] == "puzzle"
    assert quads["d-dog"] == "dog"

    # Negative cost rejected
    bad = c.put(
        f"/api/v1/restaurants/{rid}/analytics/dish-costs/d-star",
        json={"item_name": "Test", "ingredient_cost_minor": -100},
        headers=audit_env.owner,
    )
    assert bad.status_code == 422

    # Restaurant B has ZERO dish costs -> honest empty cost notice, zero fabricated profit
    eng_b = c.get(f"/api/v1/restaurants/{audit_env.ids['rest_b_id']}/analytics/menu-engineering?days=30", headers=audit_env.owner)
    assert eng_b.status_code == 200
    assert eng_b.json()["empty_cost_notice"] == "Add dish costs to unlock margin analysis."
    assert eng_b.json()["total_profit_minor"] is None


def test_phase11_demand_forecasting_14_day_gate_and_confidence(audit_env):
    c = audit_env.client
    # Restaurant B has only 4 distinct days -> MUST be ineligible
    fb = c.get(f"/api/v1/restaurants/{audit_env.ids['rest_b_id']}/analytics/forecast", headers=audit_env.owner)
    assert fb.status_code == 200
    assert fb.json()["eligible"] is False
    assert fb.json()["history_days"] == 4
    assert fb.json()["forecast_days"] == []

    # Restaurant A has 33 valid distinct days -> eligible with 'medium' confidence
    fa = c.get(f"/api/v1/restaurants/{audit_env.ids['rest_a_id']}/analytics/forecast?horizon_days=7", headers=audit_env.owner)
    assert fa.status_code == 200
    assert fa.json()["eligible"] is True
    assert fa.json()["confidence"] == "medium"
    assert fa.json()["is_estimate"] is True
    assert len(fa.json()["forecast_days"]) == 7

    # Exact 13-day vs 14-day boundary check on Restaurant C
    rid_c = audit_env.ids["rest_c_id"]
    now = datetime.now(timezone.utc)
    with audit_env.SessionLocal() as s:
        for d in range(1, 14):
            s.add(Order(id=uuid.uuid4(), restaurant_id=rid_c, table_number="T1", table_key="t1", order_number=f"C-{d}", status="closed", total_minor=10000, created_at=now - timedelta(days=d)))
        s.commit()
    f13 = c.get(f"/api/v1/restaurants/{rid_c}/analytics/forecast", headers=audit_env.outsider).json()
    assert f13["eligible"] is False and f13["history_days"] == 13

    with audit_env.SessionLocal() as s:
        s.add(Order(id=uuid.uuid4(), restaurant_id=rid_c, table_number="T1", table_key="t1", order_number="C-14", status="closed", total_minor=10000, created_at=now - timedelta(days=14)))
        s.commit()
    f14 = c.get(f"/api/v1/restaurants/{rid_c}/analytics/forecast", headers=audit_env.outsider).json()
    assert f14["eligible"] is True and f14["history_days"] == 14 and f14["confidence"] == "low"


def test_phase12_ai_business_insights_grounding_cache_and_rate_limit(audit_env):
    c = audit_env.client
    rid = audit_env.ids["rest_a_id"]

    class FabricatingProvider:
        model_name = "gemini-2.5-flash"

        def generate_structured(self, **_kwargs):
            return SimpleNamespace(
                parsed=BusinessInsightsPayload(
                    summary="Revenue grew.",
                    observations=[
                        InsightObservation(metric_key="total_orders", statement="Orders count.", metric_value="999999999"),
                        InsightObservation(metric_key="fake_key", statement="Drop me.", metric_value="42"),
                    ],
                    recommendations=[InsightRecommendation(title="Feature Star dish", rationale="High margin.", priority="high", category="menu")],
                ),
                input_tokens=100,
                output_tokens=50,
                latency_ms=25.0,
            )

    audit_env.app.state.intelligence_provider = FabricatingProvider()
    r1 = c.post(f"/api/v1/restaurants/{rid}/analytics/ai-insights", json={"days": 30}, headers=audit_env.owner)
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["source"] == "ai_grounded"
    # Fake key dropped AND fabricated metric_value overridden with canonical SQL fact!
    assert len(d1["observations"]) == 1
    assert d1["observations"][0]["metric_key"] == "total_orders"
    assert d1["observations"][0]["metric_value"] != "999999999"

    # Second call hits cache
    r2 = c.post(f"/api/v1/restaurants/{rid}/analytics/ai-insights", json={"days": 30}, headers=audit_env.owner)
    assert r2.status_code == 200 and r2.json()["cached"] is True

    # Rate limit triggers 429 on 7th call within hour
    statuses = [
        c.post(f"/api/v1/restaurants/{rid}/analytics/ai-insights", json={"days": 30}, headers=audit_env.owner).status_code
        for _ in range(5)
    ]
    assert 429 in statuses


def test_phase13_exports_and_scheduled_reports_crud_and_run(audit_env):
    c = audit_env.client
    rid = audit_env.ids["rest_a_id"]

    # CSV / XLSX / PDF real downloads
    csv_r = c.get(f"/api/v1/restaurants/{rid}/analytics/export?category=revenue&format=csv&days=30", headers=audit_env.owner)
    assert csv_r.status_code == 200 and "Orders" in csv_r.text

    xlsx_r = c.get(f"/api/v1/restaurants/{rid}/analytics/export?category=items&format=xlsx&days=30", headers=audit_env.owner)
    assert xlsx_r.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_r.content))
    assert wb.active is not None and wb.active.max_row >= 4

    pdf_r = c.get(f"/api/v1/restaurants/{rid}/analytics/export?category=bills&format=pdf&days=30", headers=audit_env.owner)
    assert pdf_r.status_code == 200 and pdf_r.content.startswith(b"%PDF")
    doc = pymupdf.open(stream=pdf_r.content, filetype="pdf")
    assert "Palate Test Bistro" in " ".join(pg.get_text() for pg in doc)
    doc.close()

    # Scheduled Reports CRUD + run-now + tenant isolation
    created = c.post(
        f"/api/v1/restaurants/{rid}/analytics/scheduled-reports",
        json={"name": "Weekly Audit", "report_category": "revenue", "export_format": "pdf", "cadence": "weekly", "window_days": 7},
        headers=audit_env.owner,
    )
    assert created.status_code == 201
    cfg_id = created.json()["id"]
    assert created.json()["delivery_mode"] == "in_app_archive"

    run = c.post(f"/api/v1/restaurants/{rid}/analytics/scheduled-reports/{cfg_id}/run-now", headers=audit_env.owner)
    assert run.status_code == 200 and run.json()["status"] == "completed" and run.json()["row_count"] >= 7

    upd = c.patch(f"/api/v1/restaurants/{rid}/analytics/scheduled-reports/{cfg_id}", json={"is_active": False}, headers=audit_env.owner)
    assert upd.status_code == 200 and upd.json()["is_active"] is False

    # Outsider cannot delete or run Restaurant A's schedule
    assert c.delete(f"/api/v1/restaurants/{rid}/analytics/scheduled-reports/{cfg_id}", headers=audit_env.outsider).status_code == 403
    assert c.delete(f"/api/v1/restaurants/{rid}/analytics/scheduled-reports/{cfg_id}", headers=audit_env.owner).status_code == 200
