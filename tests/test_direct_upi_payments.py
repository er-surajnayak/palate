"""Direct-to-owner UPI payments: validation, config, receipt gating.

Guests pay the owner's UPI ID directly; Palate does not process or verify
payments, and no bank account details are stored. UPI details must appear
only on session/role-scoped receipts, never in public menu payloads.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock
import uuid

import pytest

from backend.app.db.models import Bill, RestaurantBillingConfig
from backend.app.services.billing import (
    BillingValidationError,
    serialize_billing_config,
    update_billing_config,
    validate_upi_id,
)
from backend.app.services.receipts.receipt_service import build_receipt_document


# --- UPI ID validation -----------------------------------------------------


@pytest.mark.parametrize(
    "raw",
    ["restaurant@okhdfcbank", "9876543210@paytm", "my.shop-1@okaxis", "ab@okicici"],
)
def test_validate_upi_id_accepts_valid(raw: str):
    assert validate_upi_id(raw) == raw
    assert validate_upi_id(f"  {raw}  ") == raw


@pytest.mark.parametrize(
    "raw",
    ["not-an-upi", "a@okaxis", "shop@", "@okaxis", "shop name@okaxis", "shop@ok axis", "shop@@okaxis"],
)
def test_validate_upi_id_rejects_invalid(raw: str):
    with pytest.raises(BillingValidationError):
        validate_upi_id(raw)


def test_validate_upi_id_empty_clears():
    assert validate_upi_id(None) is None
    assert validate_upi_id("") is None
    assert validate_upi_id("   ") is None


# --- Billing config --------------------------------------------------------


def test_serialize_billing_config_defaults_upi_off():
    data = serialize_billing_config(uuid.uuid4(), None)
    assert data["upi_id"] is None
    assert data["upi_payee_name"] is None
    assert data["accept_upi_payments"] is False


def _config(**overrides) -> RestaurantBillingConfig:
    cfg = RestaurantBillingConfig(
        id=uuid.uuid4(),
        restaurant_id=uuid.uuid4(),
        invoice_prefix="INV",
        tax_components=[],
        upi_id=None,
        upi_payee_name=None,
        accept_upi_payments=False,
    )
    for key, value in overrides.items():
        setattr(cfg, key, value)
    return cfg


def _session_returning(cfg: RestaurantBillingConfig) -> MagicMock:
    session = MagicMock()
    session.scalar.return_value = cfg
    return session


def test_update_billing_config_saves_upi_settings():
    cfg = _config()
    updated = update_billing_config(
        _session_returning(cfg),
        restaurant_id=cfg.restaurant_id,
        actor_email="owner@example.com",
        upi_id="restaurant@okhdfcbank",
        upi_payee_name="Nayak Foods",
        accept_upi_payments=True,
        fields_set={"upi_id", "upi_payee_name", "accept_upi_payments"},
    )
    assert updated.upi_id == "restaurant@okhdfcbank"
    assert updated.upi_payee_name == "Nayak Foods"
    assert updated.accept_upi_payments is True


def test_update_billing_config_rejects_invalid_upi_id():
    cfg = _config()
    with pytest.raises(BillingValidationError):
        update_billing_config(
            _session_returning(cfg),
            restaurant_id=cfg.restaurant_id,
            actor_email="owner@example.com",
            upi_id="not valid",
            fields_set={"upi_id"},
        )


def test_update_billing_config_accept_requires_upi_id():
    cfg = _config()
    with pytest.raises(BillingValidationError):
        update_billing_config(
            _session_returning(cfg),
            restaurant_id=cfg.restaurant_id,
            actor_email="owner@example.com",
            accept_upi_payments=True,
            fields_set={"accept_upi_payments"},
        )


def test_update_billing_config_clearing_upi_while_accepting_rejected():
    cfg = _config(upi_id="restaurant@okhdfcbank", accept_upi_payments=True)
    with pytest.raises(BillingValidationError):
        update_billing_config(
            _session_returning(cfg),
            restaurant_id=cfg.restaurant_id,
            actor_email="owner@example.com",
            upi_id="",
            fields_set={"upi_id"},
        )


# --- Receipt exposure gating -----------------------------------------------


def _bill(**overrides) -> Bill:
    now = datetime.now(timezone.utc)
    bill = Bill(
        id=uuid.uuid4(),
        restaurant_id=uuid.uuid4(),
        order_id=uuid.uuid4(),
        bill_number="INV-0001",
        status="finalized",
        currency="INR",
        subtotal_minor=10000,
        discount_type="flat",
        discount_bps=0,
        discount_minor=0,
        service_charge_minor=0,
        tax_breakdown=[],
        tax_total_minor=0,
        round_off_minor=0,
        grand_total_minor=10500,
        paid_minor=0,
        refunded_minor=0,
        receipt_snapshot={
            "bill_number": "INV-0001",
            "order_number": "ORD-1",
            "table_number": "4",
            "currency": "INR",
            "restaurant": {"name": "Nayak Foods", "legal_name": "Nayak Foods"},
            "items": [],
            "grand_total_minor": 10500,
        },
        created_at=now,
        finalized_at=now,
    )
    bill.payments = []
    for key, value in overrides.items():
        setattr(bill, key, value)
    return bill


def test_receipt_upi_present_when_enabled_and_balance_due():
    cfg = _config(
        upi_id="restaurant@okhdfcbank",
        upi_payee_name="Nayak Foods",
        accept_upi_payments=True,
    )
    doc = build_receipt_document(_bill(), billing_config=cfg)
    assert doc.upi_payment is not None
    assert doc.upi_payment.upi_id == "restaurant@okhdfcbank"
    assert doc.upi_payment.payee_name == "Nayak Foods"
    assert doc.upi_payment.amount_minor == 10500
    assert doc.upi_payment.currency == "INR"


def test_receipt_upi_amount_is_balance_due_after_partial_payment():
    cfg = _config(upi_id="restaurant@okhdfcbank", accept_upi_payments=True)
    doc = build_receipt_document(
        _bill(status="partially_paid", paid_minor=5000), billing_config=cfg
    )
    assert doc.upi_payment is not None
    assert doc.upi_payment.amount_minor == 5500


def test_receipt_upi_absent_by_default_and_when_disabled():
    bill = _bill()
    assert build_receipt_document(bill).upi_payment is None
    assert build_receipt_document(bill, billing_config=None).upi_payment is None
    disabled = _config(upi_id="restaurant@okhdfcbank", accept_upi_payments=False)
    assert build_receipt_document(bill, billing_config=disabled).upi_payment is None
    no_id = _config(upi_id=None, accept_upi_payments=True)
    assert build_receipt_document(bill, billing_config=no_id).upi_payment is None


def test_receipt_upi_absent_when_paid_or_void():
    cfg = _config(upi_id="restaurant@okhdfcbank", accept_upi_payments=True)
    paid = _bill(status="paid", paid_minor=10500)
    assert build_receipt_document(paid, billing_config=cfg).upi_payment is None
    void = _bill(status="void")
    assert build_receipt_document(void, billing_config=cfg).upi_payment is None


def test_upi_never_in_public_menu_payload_code():
    public_router = Path("backend/app/api/routers/public.py").read_text()
    assert "upi_id" not in public_router
    assert "accept_upi_payments" not in public_router
