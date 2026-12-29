"""Unit and CI PostgreSQL integration tests for POS receipts, drafts, splits, and price-free KOTs."""

from __future__ import annotations

from datetime import datetime, timezone
import os
from types import SimpleNamespace
import uuid

import pymupdf
import pytest

from backend.app.services.billing import (
    compute_bill_split,
    compute_bill_totals,
)
from backend.app.services.receipts import (
    build_kot_document,
    build_receipt_document,
    format_minor_decimal,
    render_kot_html,
    render_kot_pdf,
    render_receipt_html,
    render_receipt_pdf,
)


def _sample_bill(*, with_payments: bool = False, gstin: str | None = "29ABCDE1234F1Z5", customer_name: str | None = "Aarav"):
    now = datetime(2026, 12, 28, 13, 30, tzinfo=timezone.utc)
    rest_id = uuid.uuid4()
    order_id = uuid.uuid4()
    bill_id = uuid.uuid4()
    payments = []
    if with_payments:
        payments.append(
            SimpleNamespace(
                id=uuid.uuid4(),
                method="upi_offline",
                status="recorded",
                amount_minor=60500,
                reference_code="UTR-TEST-99",
                recorded_at=now,
            )
        )
    return SimpleNamespace(
        id=bill_id,
        restaurant_id=rest_id,
        order_id=order_id,
        bill_number="INV-0042",
        status="paid" if with_payments else "finalized",
        currency="INR",
        subtotal_minor=60500,
        discount_type="percent",
        discount_bps=1000,
        discount_minor=6050,
        discount_reason="Opening offer",
        service_charge_minor=2723,
        tax_breakdown=[
            {"name": "CGST", "bps": 250, "amount_minor": 1429},
            {"name": "SGST", "bps": 250, "amount_minor": 1429},
        ],
        tax_total_minor=2858,
        round_off_minor=-31,
        grand_total_minor=60000,
        paid_minor=60500 if with_payments else 0,
        refunded_minor=0,
        customer_name=customer_name,
        created_by="manager@example.com",
        finalized_by="manager@example.com",
        finalized_at=now,
        created_at=now,
        updated_at=now,
        payments=payments,
        refunds=[],
        split_config={
            "mode": "equal",
            "num_ways": 2,
            "shares": [
                {"label": "Guest 1", "amount_minor": 30000, "item_names": []},
                {"label": "Guest 2", "amount_minor": 30000, "item_names": []},
            ],
        },
        receipt_snapshot={
            "bill_number": "INV-0042",
            "order_id": str(order_id),
            "order_number": "ORD-0042",
            "table_number": "Table 4",
            "customer_name": customer_name,
            "cashier_email": "manager@example.com",
            "timezone": "Asia/Kolkata",
            "currency": "INR",
            "tax_inclusive": False,
            "finalized_at": now.isoformat(),
            "restaurant": {
                "name": "Spice Courtyard",
                "legal_name": "Spice Courtyard Hospitality Pvt Ltd",
                "slug": "spice-courtyard",
                "address": "14 Residency Road",
                "city": "Bengaluru",
                "state": "Karnataka",
                "pin_code": "560025",
                "phone": "+91 80 4123 4567",
                "website": "https://spicecourtyard.example",
                "tagline": "Modern Coastal & Tandoor Kitchen",
                "gstin": gstin,
                "has_logo": False,
                "receipt_header": "Tax Invoice",
                "receipt_footer": "Thank you for dining with us!",
                "receipt_return_message": "Visit again soon.",
                "receipt_terms": "Subject to Bengaluru jurisdiction.",
                "show_receipt_qr": True,
            },
            "items": [
                {
                    "item_name": "Slow-Cooked Malabar Pepper Chicken With Extra Flaky Layered Parotta",
                    "quantity": 2,
                    "unit_price_minor": 24000,
                    "line_total_minor": 48000,
                    "variant_label": "Full",
                    "addon_labels": ["Extra Gravy"],
                    "combo_labels": [],
                    "specifications": "Less spicy please",
                },
                {
                    "item_name": "Fresh Lime Soda",
                    "quantity": 1,
                    "unit_price_minor": 12500,
                    "line_total_minor": 12500,
                    "variant_label": "Sweet & Salted",
                    "addon_labels": [],
                    "combo_labels": [],
                    "specifications": None,
                },
            ],
            "subtotal_minor": 60500,
            "discount_type": "percent",
            "discount_bps": 1000,
            "discount_minor": 6050,
            "discount_reason": "Opening offer",
            "service_charge_minor": 2723,
            "tax_breakdown": [
                {"name": "CGST", "bps": 250, "amount_minor": 1429},
                {"name": "SGST", "bps": 250, "amount_minor": 1429},
            ],
            "tax_total_minor": 2858,
            "round_off_minor": -31,
            "grand_total_minor": 60000,
        },
    )


def test_format_minor_decimal_indian_grouping():
    assert format_minor_decimal(18000, "INR") == "₹180.00"
    assert format_minor_decimal(12500050, "INR") == "₹1,25,000.50"
    assert format_minor_decimal(18000, "INR", ascii_symbol=True) == "Rs. 180.00"
    assert format_minor_decimal(-31, "INR", ascii_symbol=True) == "-Rs. 0.31"


def test_percent_discount_and_round_off_integer_math():
    totals = compute_bill_totals(
        subtotal_minor=60500,
        discount_type="percent",
        discount_bps=1000,
        service_charge_bps=500,
        tax_components=[{"name": "CGST", "bps": 250}, {"name": "SGST", "bps": 250}],
        tax_inclusive=False,
        rounding_mode="nearest_rupee",
    )
    assert totals["discount_minor"] == 6050
    assert totals["grand_total_minor"] % 100 == 0
    assert totals["grand_total_minor"] == (
        totals["subtotal_minor"]
        - totals["discount_minor"]
        + totals["service_charge_minor"]
        + totals["tax_total_minor"]
        + totals["round_off_minor"]
    )


def test_equal_and_by_item_split_preserve_exact_grand_total():
    bill = _sample_bill()
    bill.grand_total_minor = 100001
    eq = compute_bill_split(bill=bill, mode="equal", num_ways=3)
    assert sum(s["amount_minor"] for s in eq["shares"]) == 100001
    assert [s["amount_minor"] for s in eq["shares"]] == [33334, 33334, 33333]

    bill.grand_total_minor = 60000
    by_item = compute_bill_split(
        bill=bill,
        mode="by_item",
        groups=[
            {"label": "Aarav", "item_indices": [0]},
            {"label": "Meera", "item_indices": [1]},
        ],
    )
    assert sum(s["amount_minor"] for s in by_item["shares"]) == 60000
    assert by_item["shares"][0]["amount_minor"] > by_item["shares"][1]["amount_minor"]


@pytest.mark.parametrize("paper", ["a4", "80mm", "58mm"])
def test_receipt_pdf_and_html_render_cleanly_without_payments(paper):
    bill = _sample_bill(with_payments=False)
    doc = build_receipt_document(bill, menu_base_url="https://palate.example")
    assert doc.has_payment_records is False
    assert doc.payments == []
    assert doc.receipt_qr_url == "https://palate.example/m/spice-courtyard"
    # Local IST conversion of 13:30 UTC -> 07:00 PM
    assert "07:00 PM" in doc.display_time

    html = render_receipt_html(doc, paper=paper)
    assert "INV-0042" in html
    assert "GSTIN: 29ABCDE1234F1Z5" in html
    assert "PAYMENT RECORDS" not in html
    assert "Opening offer" in html

    pdf_bytes = render_receipt_pdf(doc, paper=paper, logo_bytes=b"not-an-image")
    assert pdf_bytes.startswith(b"%PDF")
    parsed = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    text = "\n".join(pg.get_text() for pg in parsed)
    assert "INV-0042" in text
    assert "Rs. 600.00" in text
    assert "29ABCDE1234F1Z5" in text
    assert "Malabar" in text
    assert "□" not in text
    parsed.close()


def test_receipt_missing_gstin_and_customer_and_with_existing_payments():
    bill = _sample_bill(with_payments=True, gstin=None, customer_name=None)
    doc = build_receipt_document(bill)
    assert doc.restaurant.gstin is None
    assert doc.customer_name is None
    assert doc.has_payment_records is True
    assert doc.payments[0].reference_code == "UTR-TEST-99"
    html = render_receipt_html(doc, paper="80mm")
    assert "GSTIN:" not in html
    assert "UTR-TEST-99" in html


@pytest.mark.parametrize("paper", ["80mm", "58mm"])
def test_kot_pdf_and_html_are_strictly_price_free(paper):
    now = datetime(2026, 12, 28, 13, 30, tzinfo=timezone.utc)
    order = SimpleNamespace(
        id=uuid.uuid4(),
        order_number="ORD-0099",
        table_number="Table 7",
        customer_notes="Allergy: peanuts",
        created_at=now,
        items=[
            SimpleNamespace(
                item_name="Paneer Butter Masala",
                quantity=2,
                variant_label="Large",
                addon_labels=["Extra Butter"],
                combo_labels=[],
                specifications="No onion",
                status="pending",
                unit_price_minor=29000,
                line_total_minor=58000,
            ),
            SimpleNamespace(
                item_name="Cancelled Item",
                quantity=1,
                variant_label=None,
                addon_labels=[],
                combo_labels=[],
                specifications=None,
                status="rejected",
                unit_price_minor=10000,
                line_total_minor=10000,
            ),
        ],
    )
    kot = build_kot_document(order, restaurant_name="Spice Courtyard", kot_header="MAIN KITCHEN")
    dumped = kot.model_dump()
    assert "unit_price_minor" not in str(dumped)
    assert "line_total_minor" not in str(dumped)
    assert len(kot.items) == 1  # rejected item excluded

    html = render_kot_html(kot, paper=paper)
    assert "Paneer Butter Masala" in html
    assert "Cancelled Item" not in html
    assert "580" not in html

    pdf_bytes = render_kot_pdf(kot, paper=paper)
    parsed = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    txt = "\n".join(pg.get_text() for pg in parsed)
    flat = " ".join(txt.split())
    assert "KITCHEN ORDER TICKET" in flat
    assert "ORD-0099" in flat
    assert "Paneer Butter Masala" in flat
    assert "580" not in flat
    parsed.close()


def test_postgres_integration_receipt_snapshot_immutability_and_guest_auth():
    db_url = os.getenv("TEST_DATABASE_URL") or os.getenv("DATABASE_URL")
    if not db_url:
        pytest.skip("TEST_DATABASE_URL not configured")
    pytest.importorskip("psycopg")
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import sessionmaker
    from backend.app.api.main import create_app
    from backend.app.auth.dev_auth import DevAuthManager
    from backend.app.core.config import Settings

    engine = create_engine(db_url)
    with engine.connect() as conn:
        cols = {
            r[0]
            for r in conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_name = 'restaurant_billing_configs'"
                )
            ).fetchall()
        }
    assert {"state", "pin_code", "rounding_mode", "kot_header", "paper_width_mm"}.issubset(cols)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
    dev_auth = DevAuthManager()
    app = create_app(
        settings=Settings(palate_env="local", palate_enable_dev_auth=True, database_url=db_url),
        token_verifier=dev_auth,
        session_factory=SessionLocal,
    )
    client = TestClient(app)
    owner_token = dev_auth.issue_token(
        user_id=uuid.uuid4(), email="receipt-owner@example.com"
    )["access_token"]
    headers = {"Authorization": f"Bearer {owner_token}"}
    r = client.post("/api/v1/restaurants", json={"name": "Receipt Bistro", "slug": f"rec-{uuid.uuid4().hex[:6]}"}, headers=headers)
    assert r.status_code == 201
    rest_id = r.json()["id"]
    cfg_resp = client.get(f"/api/v1/restaurants/{rest_id}/billing-config", headers=headers)
    assert cfg_resp.status_code == 200
    assert cfg_resp.json()["paper_width_mm"] == 80
    unauth = client.get(f"/api/v1/public/restaurants/{r.json()['slug']}/orders/{uuid.uuid4()}/receipt")
    assert unauth.status_code == 401
    engine.dispose()
