"""Slice 2 production readiness: PDF UPI QR, error alerting, /ready schema.

- PDF receipt renders the gated direct-to-owner UPI QR (same upi://pay URI
  as the guest receipt) only when upi_payment details are present.
- Error alerting is env-gated: strict no-op when the webhook URL is unset,
  sanitized payload, cooldown, delivery failures swallowed.
- /ready verifies the Alembic schema head, not just SELECT 1 connectivity.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pymupdf
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.api.main import _expected_migration_heads, create_app
from backend.app.core.config import Settings
from backend.app.core.error_alerting import ErrorAlerter
from backend.app.services.receipts.receipt_pdf import build_upi_pay_uri, render_receipt_pdf
from backend.app.services.receipts.receipt_schema import (
    ReceiptDocument,
    ReceiptLineItem,
    ReceiptRestaurantInfo,
    ReceiptUpiPayment,
)


def _receipt_doc(**overrides) -> ReceiptDocument:
    doc = ReceiptDocument(
        bill_id="bill-1",
        bill_number="INV-0001",
        order_id="order-1",
        order_number="ORD-1",
        bill_status="finalized",
        bill_status_label="Bill Finalized",
        table_number="4",
        display_date="01 Jan 2027",
        display_time="01:00 PM",
        restaurant=ReceiptRestaurantInfo(name="Nayak Foods", legal_name="Nayak Foods"),
        items=[
            ReceiptLineItem(
                item_name="Masala Dosa", quantity=1,
                unit_price_minor=10500, line_total_minor=10500,
            )
        ],
        subtotal_minor=10500,
        grand_total_minor=10500,
        upi_payment=ReceiptUpiPayment(
            upi_id="restaurant@okhdfcbank",
            payee_name="Nayak Foods",
            amount_minor=10500,
            currency="INR",
        ),
    )
    for key, value in overrides.items():
        setattr(doc, key, value)
    return doc


def _pdf_text_and_images(pdf_bytes: bytes) -> tuple[str, int]:
    parsed = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    # Normalize wrapping so assertions hold on narrow 58mm paper too.
    text_out = " ".join("\n".join(page.get_text() for page in parsed).split())
    images = sum(len(page.get_images()) for page in parsed)
    parsed.close()
    return text_out, images


# --- PDF receipt UPI QR ----------------------------------------------------


def test_build_upi_pay_uri_matches_guest_receipt_format():
    assert build_upi_pay_uri(_receipt_doc()) == (
        "upi://pay?pa=restaurant%40okhdfcbank&pn=Nayak+Foods"
        "&am=105.00&cu=INR&tn=Bill+INV-0001"
    )


@pytest.mark.parametrize(
    "upi_payment",
    [
        None,
        ReceiptUpiPayment(upi_id="restaurant@okhdfcbank", amount_minor=0),
        ReceiptUpiPayment(upi_id="not valid", amount_minor=10500),
    ],
)
def test_build_upi_pay_uri_absent_when_not_payable(upi_payment):
    assert build_upi_pay_uri(_receipt_doc(upi_payment=upi_payment)) is None


@pytest.mark.parametrize("paper", ["a4", "80mm", "58mm"])
def test_receipt_pdf_renders_upi_qr_section(paper):
    text_out, images = _pdf_text_and_images(render_receipt_pdf(_receipt_doc(), paper=paper))
    assert "PAY VIA UPI" in text_out
    assert "restaurant@okhdfcbank" in text_out
    assert "105.00" in text_out
    assert "Scan to pay the restaurant directly" in text_out
    assert images >= 1  # the UPI QR image


def test_receipt_pdf_without_upi_has_no_payment_qr():
    text_out, images = _pdf_text_and_images(
        render_receipt_pdf(_receipt_doc(upi_payment=None), paper="80mm")
    )
    assert "PAY VIA UPI" not in text_out
    assert "okhdfcbank" not in text_out
    assert images == 0


def test_receipt_pdf_upi_and_menu_qr_coexist_labelled():
    doc = _receipt_doc(receipt_qr_url="https://palate.example/m/nayak-foods")
    text_out, images = _pdf_text_and_images(render_receipt_pdf(doc, paper="80mm"))
    assert "PAY VIA UPI" in text_out
    assert "Scan for digital menu" in text_out
    assert images >= 2


# --- Error alerting hook ---------------------------------------------------


def _recording_sender(calls: list):
    async def sender(url, payload, timeout):
        calls.append((url, payload, timeout))

    return sender


def test_error_alerter_noop_when_unset():
    calls: list = []
    alerter = ErrorAlerter("", sender=_recording_sender(calls))
    assert alerter.enabled is False

    async def run():
        assert alerter.notify_unhandled_error(
            request_id="req-1", method="GET",
            route_template="/api/v1/things/{id}", error_type="RuntimeError",
        ) is False
        await asyncio.sleep(0)

    asyncio.run(run())
    assert calls == []


def test_error_alerter_rejects_non_https_remote_url():
    alerter = ErrorAlerter("http://alerts.example.com/hook")
    assert alerter.enabled is False
    assert ErrorAlerter("https://alerts.example.com/hook").enabled is True
    assert ErrorAlerter("http://127.0.0.1:9999/hook").enabled is True


def test_error_alerter_sends_sanitized_payload_and_cools_down():
    calls: list = []
    now = [1000.0]
    alerter = ErrorAlerter(
        "https://alerts.example.com/hook",
        environment="production",
        cooldown_seconds=60,
        sender=_recording_sender(calls),
        clock=lambda: now[0],
    )

    async def run():
        kwargs = dict(
            request_id="req-1", method="POST",
            route_template="/api/v1/public/restaurants/{slug}/conversations/{token}",
            error_type="RuntimeError",
        )
        assert alerter.notify_unhandled_error(**kwargs) is True
        # Same route+error inside cooldown: suppressed.
        assert alerter.notify_unhandled_error(**kwargs) is False
        await asyncio.sleep(0.05)
        now[0] += 61
        assert alerter.notify_unhandled_error(**kwargs) is True
        await asyncio.sleep(0.05)

    asyncio.run(run())
    assert len(calls) == 2
    url, payload, _timeout = calls[0]
    assert url == "https://alerts.example.com/hook"
    assert payload["event"] == "palate.unhandled_error"
    assert payload["route"].endswith("/conversations/{token}")
    assert payload["error_type"] == "RuntimeError"
    assert payload["request_id"] == "req-1"
    # No exception message / concrete path / secrets in the payload.
    assert "secret" not in str(payload).lower()


def test_error_alerter_delivery_failure_is_swallowed():
    async def failing_sender(url, payload, timeout):
        raise RuntimeError("webhook down")

    alerter = ErrorAlerter(
        "https://alerts.example.com/hook", sender=failing_sender
    )

    async def run():
        assert alerter.notify_unhandled_error(
            request_id="req-2", method="GET",
            route_template="/api/v1/things", error_type="ValueError",
        ) is True
        await asyncio.sleep(0.05)  # must not raise

    asyncio.run(run())


def test_unhandled_error_handler_notifies_alerter():
    app = create_app(settings=Settings(_env_file=None))
    seen: list[dict] = []
    app.state.error_alerter = SimpleNamespace(
        notify_unhandled_error=lambda **kwargs: seen.append(kwargs) or True
    )

    @app.get("/boom-test")
    def boom():
        raise RuntimeError("private detail that must not leak")

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/boom-test")
    assert response.status_code == 500
    assert "private detail" not in response.text
    assert len(seen) == 1
    assert seen[0]["route_template"] == "/boom-test"
    assert seen[0]["error_type"] == "RuntimeError"
    assert seen[0]["method"] == "GET"


def test_unhandled_error_without_webhook_env_is_unchanged():
    app = create_app(settings=Settings(_env_file=None))
    assert app.state.error_alerter.enabled is False

    @app.get("/boom-test-2")
    def boom():
        raise RuntimeError("boom")

    with TestClient(app, raise_server_exceptions=False) as client:
        assert client.get("/boom-test-2").status_code == 500


# --- /ready schema-head check ----------------------------------------------


def _sqlite_factory(*, alembic_heads: list[str] | None):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    if alembic_heads is not None:
        with engine.begin() as conn:
            conn.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(64))"))
            for head in alembic_heads:
                conn.execute(
                    text("INSERT INTO alembic_version (version_num) VALUES (:v)"),
                    {"v": head},
                )
    return sessionmaker(bind=engine)


def test_ready_ok_when_schema_head_matches():
    heads = sorted(_expected_migration_heads())
    assert heads, "repo must have an Alembic head"
    app = create_app(
        settings=Settings(_env_file=None, PALATE_ENV="production"),
        session_factory=_sqlite_factory(alembic_heads=heads),
    )
    with TestClient(app) as client:
        response = client.get("/ready")
    assert response.status_code == 200
    assert response.json()["database"] == "connected"


def test_ready_503_when_schema_head_mismatches_without_leaking_heads():
    app = create_app(
        settings=Settings(_env_file=None, PALATE_ENV="production"),
        session_factory=_sqlite_factory(alembic_heads=["0000_stale_head"]),
    )
    with TestClient(app) as client:
        response = client.get("/ready")
    assert response.status_code == 503
    assert "migration head" in response.json()["detail"]
    assert "0000_stale_head" not in response.text
    for head in _expected_migration_heads():
        assert head not in response.text


def test_ready_503_in_production_when_alembic_table_missing():
    app = create_app(
        settings=Settings(_env_file=None, PALATE_ENV="production"),
        session_factory=_sqlite_factory(alembic_heads=None),
    )
    with TestClient(app) as client:
        assert client.get("/ready").status_code == 503


def test_ready_ok_locally_without_alembic_table():
    app = create_app(
        settings=Settings(_env_file=None),
        session_factory=_sqlite_factory(alembic_heads=None),
    )
    with TestClient(app) as client:
        assert client.get("/ready").status_code == 200


def test_ready_503_when_database_unavailable():
    def fail(_):
        raise OperationalError("private statement", {}, RuntimeError("private detail"))

    session = SimpleNamespace(execute=fail, close=lambda: None, rollback=lambda: None)
    app = create_app(settings=Settings(_env_file=None), session_factory=lambda: session)
    with TestClient(app) as client:
        response = client.get("/ready")
    assert response.status_code == 503
    assert response.json()["detail"] == "Database is unavailable."
    assert "private" not in response.text
