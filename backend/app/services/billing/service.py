"""Domain service for offline billing, Cash/UPI/Card payment recording, split tender, refunds, and receipts.

All monetary calculations use exact integer minor units (e.g., INR paise) and basis points (100 bps = 1%).
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
import hashlib
import re
from typing import Any
import uuid

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, selectinload

from backend.app.db.models import (
    AuditLog,
    Bill,
    Order,
    OrderItem,
    PaymentRecord,
    RefundRecord,
    Restaurant,
    RestaurantBillingConfig,
)


class PaymentMethod(str, Enum):
    CASH = "cash"
    UPI_OFFLINE = "upi_offline"
    CARD_POS = "card_pos"
    OTHER = "other"


class PaymentStatus(str, Enum):
    RECORDED = "recorded"
    REFUNDED = "refunded"
    VOIDED = "voided"


class BillStatus(str, Enum):
    DRAFT = "draft"
    FINALIZED = "finalized"
    PARTIALLY_PAID = "partially_paid"
    PAID = "paid"
    VOID = "void"
    REFUNDED = "refunded"


class BillingNotFoundError(LookupError):
    pass


class BillingValidationError(ValueError):
    pass


class BillingConflictError(RuntimeError):
    pass


# Direct-to-owner UPI ID (VPA) format, e.g. ``restaurant@okhdfcbank``.
# Deliberately permissive on the handle part; PSP suffix is alphabetic.
UPI_ID_PATTERN = re.compile(r"^[a-zA-Z0-9._-]{2,}@[a-zA-Z]{2,}$")


def validate_upi_id(raw: str | None) -> str | None:
    """Normalize/validate a UPI ID; empty input clears it (returns None)."""
    if raw is None:
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    if any(ch.isspace() for ch in cleaned) or not UPI_ID_PATTERN.match(cleaned):
        raise BillingValidationError(
            "Enter a valid UPI ID, for example restaurant@okhdfcbank."
        )
    return cleaned


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _advisory_lock_key(namespace: str, key: str) -> int:
    digest = hashlib.blake2b(f"{namespace}:{key}".encode("utf-8"), digest_size=8).digest()
    return int.from_bytes(digest, byteorder="big", signed=True)


def _acquire_billing_lock(session: Session, restaurant_id: uuid.UUID) -> None:
    """Serialize bill numbering and financial mutations per restaurant inside the transaction."""
    bind = session.get_bind()
    if bind is None or bind.dialect.name != "postgresql":
        return  # SQLite test harness: no advisory locks (production is PostgreSQL)
    lock_id = _advisory_lock_key("palate_billing", str(restaurant_id))
    session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": lock_id})


def _round_half_up_div(numerator: int, denominator: int) -> int:
    """Exact integer round-half-up division without floating-point arithmetic."""
    if denominator <= 0:
        raise ValueError("Denominator must be positive.")
    return (numerator + denominator // 2) // denominator


def _normalize_tax_components(raw_components: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for comp in raw_components or []:
        name = str(comp.get("name", "")).strip()
        if not name:
            raise BillingValidationError("Tax component name is required.")
        try:
            bps = int(comp.get("bps", 0))
        except (TypeError, ValueError) as exc:
            raise BillingValidationError(f"Tax rate for '{name}' must be an integer in basis points.") from exc
        if bps < 0 or bps > 5000:
            raise BillingValidationError(f"Tax rate for '{name}' must be between 0% and 50%.")
        normalized.append({"name": name[:64], "bps": bps})
    return normalized


def _compute_round_off(pre_round_minor: int, rounding_mode: str) -> int:
    """Compute signed integer minor-unit round-off to nearest 100-minor-unit (Rs. 1) increment."""
    if rounding_mode == "none":
        return 0
    rem = pre_round_minor % 100
    if rem == 0:
        return 0
    if rounding_mode == "nearest_rupee":
        return (100 - rem) if rem >= 50 else -rem
    if rounding_mode == "floor_rupee":
        return -rem
    if rounding_mode == "ceil_rupee":
        return 100 - rem
    raise BillingValidationError(
        f"Unsupported rounding_mode '{rounding_mode}'. Expected none, nearest_rupee, floor_rupee, or ceil_rupee."
    )


def compute_bill_totals(
    *,
    subtotal_minor: int,
    discount_minor: int = 0,
    discount_type: str = "flat",
    discount_bps: int = 0,
    service_charge_bps: int = 0,
    tax_components: list[dict[str, Any]] | None = None,
    tax_inclusive: bool = False,
    rounding_mode: str = "none",
) -> dict[str, Any]:
    """Compute exact integer minor-unit bill totals with zero floating-point arithmetic."""
    if subtotal_minor < 0:
        raise BillingValidationError("Subtotal cannot be negative.")
    if discount_type not in {"flat", "percent"}:
        raise BillingValidationError("discount_type must be 'flat' or 'percent'.")
    if discount_type == "percent":
        if discount_bps < 0 or discount_bps > 10_000:
            raise BillingValidationError("Percentage discount must be between 0% and 100%.")
        effective_discount = _round_half_up_div(subtotal_minor * int(discount_bps), 10_000)
    else:
        effective_discount = int(discount_minor)
        discount_bps = 0
    if effective_discount < 0:
        raise BillingValidationError("Discount cannot be negative.")
    if effective_discount > subtotal_minor:
        raise BillingValidationError("Discount cannot exceed the subtotal.")
    if service_charge_bps < 0 or service_charge_bps > 5000:
        raise BillingValidationError("Service charge must be between 0% and 50%.")

    normalized_taxes = _normalize_tax_components(tax_components)
    net_subtotal = subtotal_minor - effective_discount
    service_charge_minor = _round_half_up_div(net_subtotal * service_charge_bps, 10_000)
    taxable_base = net_subtotal + service_charge_minor

    tax_breakdown: list[dict[str, Any]] = []
    tax_total_minor = 0

    if tax_inclusive:
        total_bps = sum(c["bps"] for c in normalized_taxes)
        if total_bps > 0 and taxable_base > 0:
            # Extract included tax from taxable_base: base = taxable_base * 10000 / (10000 + total_bps)
            base_ex_tax = _round_half_up_div(taxable_base * 10_000, 10_000 + total_bps)
            total_extracted = taxable_base - base_ex_tax
            remaining = total_extracted
            for idx, comp in enumerate(normalized_taxes):
                if idx == len(normalized_taxes) - 1:
                    amount = remaining
                else:
                    amount = _round_half_up_div(total_extracted * comp["bps"], total_bps)
                    remaining -= amount
                tax_breakdown.append(
                    {"name": comp["name"], "bps": comp["bps"], "amount_minor": amount}
                )
            tax_total_minor = total_extracted
        pre_round_total = taxable_base
    else:
        for comp in normalized_taxes:
            amount = _round_half_up_div(taxable_base * comp["bps"], 10_000)
            tax_breakdown.append(
                {"name": comp["name"], "bps": comp["bps"], "amount_minor": amount}
            )
            tax_total_minor += amount
        pre_round_total = taxable_base + tax_total_minor

    round_off_minor = _compute_round_off(pre_round_total, rounding_mode or "none")
    grand_total_minor = max(0, pre_round_total + round_off_minor)

    return {
        "subtotal_minor": subtotal_minor,
        "discount_type": discount_type,
        "discount_bps": int(discount_bps),
        "discount_minor": effective_discount,
        "service_charge_minor": service_charge_minor,
        "tax_breakdown": tax_breakdown,
        "tax_total_minor": tax_total_minor,
        "round_off_minor": round_off_minor,
        "grand_total_minor": grand_total_minor,
    }


def derive_bill_status(
    *,
    current_status: str,
    grand_total_minor: int,
    gross_paid_minor: int,
    refunded_minor: int,
) -> BillStatus:
    """Determine authoritative bill lifecycle status from integer minor-unit totals."""
    if current_status == BillStatus.VOID.value:
        return BillStatus.VOID
    net_paid = max(0, gross_paid_minor - refunded_minor)
    if refunded_minor > 0 and net_paid == 0:
        return BillStatus.REFUNDED
    if net_paid == 0:
        return BillStatus.FINALIZED
    if net_paid < grand_total_minor:
        return BillStatus.PARTIALLY_PAID
    return BillStatus.PAID


def validate_payment_submission(
    *,
    bill_status: str,
    grand_total_minor: int,
    net_paid_minor: int,
    amount_minor: int,
    method: str,
) -> PaymentMethod:
    """Validate an offline payment submission against bill state and outstanding balance."""
    try:
        parsed_method = PaymentMethod(method)
    except ValueError as exc:
        raise BillingValidationError(
            f"Unsupported payment method '{method}'. Expected one of: cash, upi_offline, card_pos, other."
        ) from exc

    if bill_status == BillStatus.VOID.value:
        raise BillingConflictError("Cannot record payment against a voided bill.")
    if bill_status == BillStatus.PAID.value:
        raise BillingConflictError("This bill is already fully paid.")
    if bill_status == BillStatus.REFUNDED.value:
        raise BillingConflictError("Cannot record payment against a fully refunded bill.")
    if bill_status not in {BillStatus.FINALIZED.value, BillStatus.PARTIALLY_PAID.value}:
        raise BillingValidationError(f"Bill in status '{bill_status}' cannot accept payments.")

    if amount_minor <= 0:
        raise BillingValidationError("Payment amount must be greater than zero.")

    outstanding = max(0, grand_total_minor - net_paid_minor)
    if outstanding <= 0:
        raise BillingConflictError("This bill has no outstanding balance.")
    if amount_minor > outstanding:
        raise BillingValidationError(
            f"Payment amount ({amount_minor} minor units) exceeds outstanding balance ({outstanding} minor units)."
        )

    return parsed_method


def validate_refund_submission(
    *,
    payment_status: str,
    payment_amount_minor: int,
    already_refunded_for_payment: int,
    amount_minor: int,
    reason: str,
) -> None:
    """Validate a refund request without deleting or exceeding the original payment."""
    if payment_status == PaymentStatus.VOIDED.value:
        raise BillingConflictError("Cannot refund a voided payment record.")
    if not reason or not reason.strip():
        raise BillingValidationError("A refund reason is required for audit compliance.")
    if amount_minor <= 0:
        raise BillingValidationError("Refund amount must be greater than zero.")

    refundable = max(0, payment_amount_minor - already_refunded_for_payment)
    if refundable <= 0:
        raise BillingConflictError("This payment has already been fully refunded.")
    if amount_minor > refundable:
        raise BillingValidationError(
            f"Refund amount ({amount_minor} minor units) exceeds refundable balance ({refundable} minor units)."
        )


def serialize_billing_config(
    restaurant_id: uuid.UUID,
    config: RestaurantBillingConfig | None,
) -> dict[str, Any]:
    if config is None:
        return {
            "restaurant_id": str(restaurant_id),
            "legal_name": None,
            "gstin": None,
            "state": None,
            "pin_code": None,
            "tagline": None,
            "show_gstin": True,
            "tax_inclusive": False,
            "tax_components": [],
            "service_charge_bps": 0,
            "rounding_mode": "none",
            "invoice_prefix": "INV",
            "receipt_header": None,
            "receipt_footer": "Thank you for dining with us!",
            "receipt_terms": None,
            "receipt_return_message": None,
            "kot_header": None,
            "show_receipt_qr": False,
            "paper_width_mm": 80,
            "upi_id": None,
            "upi_payee_name": None,
            "accept_upi_payments": False,
            "updated_at": None,
        }
    return {
        "restaurant_id": str(config.restaurant_id),
        "legal_name": config.legal_name,
        "gstin": config.gstin,
        "state": config.state,
        "pin_code": config.pin_code,
        "tagline": config.tagline,
        "show_gstin": bool(config.show_gstin),
        "tax_inclusive": config.tax_inclusive,
        "tax_components": list(config.tax_components or []),
        "service_charge_bps": config.service_charge_bps,
        "rounding_mode": config.rounding_mode or "none",
        "invoice_prefix": config.invoice_prefix,
        "receipt_header": config.receipt_header,
        "receipt_footer": config.receipt_footer,
        "receipt_terms": config.receipt_terms,
        "receipt_return_message": config.receipt_return_message,
        "kot_header": config.kot_header,
        "show_receipt_qr": bool(config.show_receipt_qr),
        "paper_width_mm": int(config.paper_width_mm or 80),
        "upi_id": config.upi_id,
        "upi_payee_name": config.upi_payee_name,
        "accept_upi_payments": bool(config.accept_upi_payments),
        "updated_at": config.updated_at.isoformat() if config.updated_at else None,
    }


def get_billing_config(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
) -> RestaurantBillingConfig | None:
    return session.scalar(
        select(RestaurantBillingConfig).where(
            RestaurantBillingConfig.restaurant_id == restaurant_id
        )
    )


def update_billing_config(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    actor_email: str,
    legal_name: str | None = None,
    gstin: str | None = None,
    state: str | None = None,
    pin_code: str | None = None,
    tagline: str | None = None,
    show_gstin: bool | None = None,
    tax_inclusive: bool | None = None,
    tax_components: list[dict[str, Any]] | None = None,
    service_charge_bps: int | None = None,
    rounding_mode: str | None = None,
    invoice_prefix: str | None = None,
    receipt_header: str | None = None,
    receipt_footer: str | None = None,
    receipt_terms: str | None = None,
    receipt_return_message: str | None = None,
    kot_header: str | None = None,
    show_receipt_qr: bool | None = None,
    paper_width_mm: int | None = None,
    upi_id: str | None = None,
    upi_payee_name: str | None = None,
    accept_upi_payments: bool | None = None,
    fields_set: set[str] | None = None,
) -> RestaurantBillingConfig:
    provided = fields_set if fields_set is not None else {
        "legal_name",
        "gstin",
        "state",
        "pin_code",
        "tagline",
        "show_gstin",
        "tax_inclusive",
        "tax_components",
        "service_charge_bps",
        "rounding_mode",
        "invoice_prefix",
        "receipt_header",
        "receipt_footer",
        "receipt_terms",
        "receipt_return_message",
        "kot_header",
        "show_receipt_qr",
        "paper_width_mm",
        "upi_id",
        "upi_payee_name",
        "accept_upi_payments",
    }
    config = get_billing_config(session, restaurant_id=restaurant_id)
    if config is None:
        config = RestaurantBillingConfig(
            restaurant_id=restaurant_id,
            invoice_prefix="INV",
            receipt_footer="Thank you for dining with us!",
        )
        session.add(config)
        session.flush()

    if "legal_name" in provided:
        config.legal_name = legal_name.strip() if legal_name and legal_name.strip() else None
    if "gstin" in provided:
        config.gstin = gstin.strip().upper() if gstin and gstin.strip() else None
    if "state" in provided:
        config.state = state.strip() if state and state.strip() else None
    if "pin_code" in provided:
        config.pin_code = pin_code.strip() if pin_code and pin_code.strip() else None
    if "tagline" in provided:
        config.tagline = tagline.strip() if tagline and tagline.strip() else None
    if "show_gstin" in provided and show_gstin is not None:
        config.show_gstin = bool(show_gstin)
    if "tax_inclusive" in provided and tax_inclusive is not None:
        config.tax_inclusive = bool(tax_inclusive)
    if "tax_components" in provided:
        config.tax_components = _normalize_tax_components(tax_components)
    if "service_charge_bps" in provided and service_charge_bps is not None:
        if service_charge_bps < 0 or service_charge_bps > 5000:
            raise BillingValidationError("Service charge must be between 0% and 50%.")
        config.service_charge_bps = int(service_charge_bps)
    if "rounding_mode" in provided and rounding_mode is not None:
        if rounding_mode not in {"none", "nearest_rupee", "floor_rupee", "ceil_rupee"}:
            raise BillingValidationError("Invalid rounding_mode.")
        config.rounding_mode = rounding_mode
    if "invoice_prefix" in provided and invoice_prefix is not None:
        cleaned = invoice_prefix.strip().upper()
        if not cleaned or len(cleaned) > 16:
            raise BillingValidationError("Invoice prefix must be 1–16 characters.")
        config.invoice_prefix = cleaned
    if "receipt_header" in provided:
        config.receipt_header = receipt_header.strip() if receipt_header and receipt_header.strip() else None
    if "receipt_footer" in provided:
        config.receipt_footer = receipt_footer.strip() if receipt_footer and receipt_footer.strip() else None
    if "receipt_terms" in provided:
        config.receipt_terms = receipt_terms.strip() if receipt_terms and receipt_terms.strip() else None
    if "receipt_return_message" in provided:
        config.receipt_return_message = (
            receipt_return_message.strip() if receipt_return_message and receipt_return_message.strip() else None
        )
    if "kot_header" in provided:
        config.kot_header = kot_header.strip() if kot_header and kot_header.strip() else None
    if "show_receipt_qr" in provided and show_receipt_qr is not None:
        config.show_receipt_qr = bool(show_receipt_qr)
    if "paper_width_mm" in provided and paper_width_mm is not None:
        if int(paper_width_mm) not in {58, 80, 210}:
            raise BillingValidationError("paper_width_mm must be 58, 80, or 210.")
        config.paper_width_mm = int(paper_width_mm)
    if "upi_id" in provided:
        config.upi_id = validate_upi_id(upi_id)
    if "upi_payee_name" in provided:
        config.upi_payee_name = (
            upi_payee_name.strip() if upi_payee_name and upi_payee_name.strip() else None
        )
    if "accept_upi_payments" in provided and accept_upi_payments is not None:
        config.accept_upi_payments = bool(accept_upi_payments)
    if config.accept_upi_payments and not config.upi_id:
        raise BillingValidationError(
            "Add a UPI ID before accepting direct UPI payments."
        )

    session.add(
        AuditLog(
            restaurant_id=restaurant_id,
            action="billing_config_updated",
            actor=actor_email,
            details={"invoice_prefix": config.invoice_prefix, "tax_inclusive": config.tax_inclusive},
        )
    )
    session.flush()
    return config


def _load_bill_for_update(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    bill_id: uuid.UUID,
) -> Bill:
    bill = session.scalar(
        select(Bill)
        .options(selectinload(Bill.payments), selectinload(Bill.refunds))
        .where(Bill.id == bill_id, Bill.restaurant_id == restaurant_id)
        .with_for_update()
    )
    if bill is None:
        raise BillingNotFoundError("Bill not found for this restaurant.")
    return bill


def _build_receipt_snapshot(
    *,
    restaurant: Restaurant,
    config: RestaurantBillingConfig | None,
    order: Order,
    live_items: list[OrderItem],
    totals: dict[str, Any],
    discount_reason: str | None,
    tax_inclusive: bool,
    bill_number: str,
    finalized_at: datetime,
    customer_name: str | None = None,
    cashier_email: str | None = None,
) -> dict[str, Any]:
    show_gstin = bool(config.show_gstin) if config else True
    return {
        "bill_number": bill_number,
        "order_id": str(order.id),
        "order_number": order.order_number,
        "table_number": order.table_number,
        "customer_name": customer_name,
        "cashier_email": cashier_email,
        "timezone": restaurant.timezone or "Asia/Kolkata",
        "currency": order.currency or restaurant.currency or "INR",
        "restaurant": {
            "name": restaurant.name,
            "legal_name": (config.legal_name if config and config.legal_name else restaurant.name),
            "slug": restaurant.slug,
            "address": restaurant.address,
            "city": restaurant.city,
            "state": config.state if config else None,
            "pin_code": config.pin_code if config else None,
            "country": restaurant.country,
            "phone": restaurant.phone,
            "website": restaurant.website,
            "tagline": config.tagline if config else None,
            "gstin": (config.gstin if (config and show_gstin) else None),
            "has_logo": bool(restaurant.logo_storage_key),
            "receipt_header": config.receipt_header if config else None,
            "receipt_footer": (
                config.receipt_footer if config and config.receipt_footer is not None else "Thank you for dining with us!"
            ),
            "receipt_terms": config.receipt_terms if config else None,
            "receipt_return_message": config.receipt_return_message if config else None,
            "kot_header": config.kot_header if config else None,
            "show_receipt_qr": bool(config.show_receipt_qr) if config else False,
        },
        "items": [
            {
                "item_name": it.item_name,
                "quantity": it.quantity,
                "variant_label": it.variant_label,
                "addon_labels": list(it.addon_labels or []),
                "combo_labels": list(it.combo_labels or []),
                "specifications": it.specifications,
                "unit_price_minor": it.unit_price_minor,
                "line_total_minor": it.line_total_minor,
            }
            for it in live_items
        ],
        "subtotal_minor": totals["subtotal_minor"],
        "discount_type": totals.get("discount_type", "flat"),
        "discount_bps": totals.get("discount_bps", 0),
        "discount_minor": totals["discount_minor"],
        "discount_reason": discount_reason,
        "service_charge_minor": totals["service_charge_minor"],
        "round_off_minor": totals.get("round_off_minor", 0),
        "tax_inclusive": tax_inclusive,
        "tax_breakdown": totals["tax_breakdown"],
        "tax_total_minor": totals["tax_total_minor"],
        "grand_total_minor": totals["grand_total_minor"],
        "finalized_at": finalized_at.isoformat(),
    }


def generate_bill_for_order(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    order_id: uuid.UUID,
    actor_email: str,
    discount_minor: int = 0,
    discount_type: str = "flat",
    discount_bps: int = 0,
    discount_reason: str | None = None,
    customer_name: str | None = None,
    as_draft: bool = False,
) -> tuple[Bill, bool]:
    """Create a bill (draft or finalized with frozen receipt snapshot) for an order, or return existing active bill.

    Returns (bill, created).
    """
    _acquire_billing_lock(session, restaurant_id)

    order = session.scalar(
        select(Order)
        .options(selectinload(Order.items))
        .where(Order.id == order_id, Order.restaurant_id == restaurant_id)
    )
    if order is None:
        raise BillingNotFoundError("Order not found for this restaurant.")
    if order.status == "rejected":
        raise BillingValidationError("Cannot generate a bill for a rejected order.")

    existing = session.scalar(
        select(Bill)
        .options(selectinload(Bill.payments), selectinload(Bill.refunds))
        .where(
            Bill.restaurant_id == restaurant_id,
            Bill.order_id == order_id,
            Bill.status != BillStatus.VOID.value,
        )
    )
    if existing is not None:
        return existing, False

    live_items = [it for it in order.items if it.status != "rejected"]
    if not live_items:
        raise BillingValidationError("Cannot generate a bill for an order with no billable items.")

    restaurant = session.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise BillingNotFoundError("Restaurant not found.")

    config = get_billing_config(session, restaurant_id=restaurant_id)
    subtotal_minor = sum(int(it.line_total_minor) for it in live_items)
    clean_discount_reason = (
        discount_reason.strip() if discount_reason and discount_reason.strip() else None
    )
    clean_customer_name = customer_name.strip()[:120] if customer_name and customer_name.strip() else None

    totals = compute_bill_totals(
        subtotal_minor=subtotal_minor,
        discount_minor=discount_minor,
        discount_type=discount_type,
        discount_bps=discount_bps,
        service_charge_bps=config.service_charge_bps if config else 0,
        tax_components=list(config.tax_components or []) if config else [],
        tax_inclusive=bool(config.tax_inclusive) if config else False,
        rounding_mode=config.rounding_mode if config and config.rounding_mode else "none",
    )

    prefix = config.invoice_prefix if config and config.invoice_prefix else "INV"
    bill_count = int(
        session.scalar(select(func.count(Bill.id)).where(Bill.restaurant_id == restaurant_id)) or 0
    )
    bill_number = f"{prefix}-{bill_count + 1:04d}"
    now = _utcnow()

    snapshot = _build_receipt_snapshot(
        restaurant=restaurant,
        config=config,
        order=order,
        live_items=live_items,
        totals=totals,
        discount_reason=clean_discount_reason,
        tax_inclusive=bool(config.tax_inclusive) if config else False,
        bill_number=bill_number,
        finalized_at=now,
        customer_name=clean_customer_name,
        cashier_email=actor_email,
    )

    bill = Bill(
        restaurant_id=restaurant_id,
        order_id=order.id,
        bill_number=bill_number,
        status=BillStatus.DRAFT.value if as_draft else BillStatus.FINALIZED.value,
        currency=order.currency or restaurant.currency or "INR",
        subtotal_minor=totals["subtotal_minor"],
        discount_type=totals["discount_type"],
        discount_bps=totals["discount_bps"],
        discount_minor=totals["discount_minor"],
        discount_reason=clean_discount_reason,
        service_charge_minor=totals["service_charge_minor"],
        round_off_minor=totals["round_off_minor"],
        tax_breakdown=totals["tax_breakdown"],
        tax_total_minor=totals["tax_total_minor"],
        grand_total_minor=totals["grand_total_minor"],
        paid_minor=0,
        refunded_minor=0,
        customer_name=clean_customer_name,
        receipt_snapshot=snapshot,
        version=1,
        created_by=actor_email,
        finalized_at=None if as_draft else now,
        finalized_by=None if as_draft else actor_email,
        created_at=now,
        updated_at=now,
    )
    session.add(bill)
    session.flush()

    session.add(
        AuditLog(
            restaurant_id=restaurant_id,
            menu_id=order.menu_id,
            action="bill_draft_created" if as_draft else "bill_generated",
            actor=actor_email,
            details={
                "bill_id": str(bill.id),
                "bill_number": bill.bill_number,
                "order_id": str(order.id),
                "order_number": order.order_number,
                "grand_total_minor": bill.grand_total_minor,
            },
        )
    )
    session.flush()
    return _load_bill_for_update(session, restaurant_id=restaurant_id, bill_id=bill.id), True


def refresh_draft_bill(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    bill_id: uuid.UUID,
    actor_email: str,
    discount_minor: int | None = None,
    discount_type: str | None = None,
    discount_bps: int | None = None,
    discount_reason: str | None = None,
    customer_name: str | None = None,
) -> Bill:
    """Recompute totals on a draft bill from current non-rejected order items."""
    _acquire_billing_lock(session, restaurant_id)
    bill = _load_bill_for_update(session, restaurant_id=restaurant_id, bill_id=bill_id)
    if bill.status != BillStatus.DRAFT.value:
        raise BillingConflictError("Only draft bills can be refreshed. Finalized snapshots are immutable.")

    order = session.scalar(
        select(Order)
        .options(selectinload(Order.items))
        .where(Order.id == bill.order_id, Order.restaurant_id == restaurant_id)
    )
    if order is None:
        raise BillingNotFoundError("Order not found for this bill.")
    live_items = [it for it in order.items if it.status != "rejected"]
    if not live_items:
        raise BillingValidationError("Cannot refresh bill: no non-rejected order items remain.")

    restaurant = session.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise BillingNotFoundError("Restaurant not found.")
    config = get_billing_config(session, restaurant_id=restaurant_id)

    eff_type = discount_type or bill.discount_type or "flat"
    eff_bps = bill.discount_bps if discount_bps is None else discount_bps
    eff_minor = bill.discount_minor if discount_minor is None else discount_minor
    eff_reason = (
        discount_reason.strip() if discount_reason and discount_reason.strip() else None
        if discount_reason is not None
        else bill.discount_reason
    )
    eff_customer = (
        customer_name.strip()[:120] if customer_name and customer_name.strip() else None
        if customer_name is not None
        else bill.customer_name
    )

    subtotal_minor = sum(int(it.line_total_minor) for it in live_items)
    totals = compute_bill_totals(
        subtotal_minor=subtotal_minor,
        discount_minor=eff_minor,
        discount_type=eff_type,
        discount_bps=eff_bps,
        service_charge_bps=config.service_charge_bps if config else 0,
        tax_components=list(config.tax_components or []) if config else [],
        tax_inclusive=bool(config.tax_inclusive) if config else False,
        rounding_mode=config.rounding_mode if config and config.rounding_mode else "none",
    )
    now = _utcnow()
    bill.subtotal_minor = totals["subtotal_minor"]
    bill.discount_type = totals["discount_type"]
    bill.discount_bps = totals["discount_bps"]
    bill.discount_minor = totals["discount_minor"]
    bill.discount_reason = eff_reason
    bill.service_charge_minor = totals["service_charge_minor"]
    bill.round_off_minor = totals["round_off_minor"]
    bill.tax_breakdown = totals["tax_breakdown"]
    bill.tax_total_minor = totals["tax_total_minor"]
    bill.grand_total_minor = totals["grand_total_minor"]
    bill.customer_name = eff_customer
    bill.receipt_snapshot = _build_receipt_snapshot(
        restaurant=restaurant,
        config=config,
        order=order,
        live_items=live_items,
        totals=totals,
        discount_reason=eff_reason,
        tax_inclusive=bool(config.tax_inclusive) if config else False,
        bill_number=bill.bill_number,
        finalized_at=now,
        customer_name=eff_customer,
        cashier_email=actor_email,
    )
    bill.version = (bill.version or 1) + 1
    bill.updated_at = now
    session.flush()
    return bill


def finalize_draft_bill(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    bill_id: uuid.UUID,
    actor_email: str,
) -> Bill:
    """Finalize a draft bill and freeze its immutable receipt_snapshot."""
    _acquire_billing_lock(session, restaurant_id)
    bill = _load_bill_for_update(session, restaurant_id=restaurant_id, bill_id=bill_id)
    if bill.status == BillStatus.FINALIZED.value:
        return bill
    if bill.status != BillStatus.DRAFT.value:
        raise BillingConflictError(f"Bill in status '{bill.status}' cannot be finalized.")

    order = session.scalar(
        select(Order)
        .options(selectinload(Order.items))
        .where(Order.id == bill.order_id, Order.restaurant_id == restaurant_id)
    )
    restaurant = session.get(Restaurant, restaurant_id)
    if order is None or restaurant is None:
        raise BillingNotFoundError("Order or restaurant not found for this bill.")
    config = get_billing_config(session, restaurant_id=restaurant_id)
    live_items = [it for it in order.items if it.status != "rejected"]
    if not live_items:
        raise BillingValidationError("Cannot finalize bill with no billable items.")

    totals = compute_bill_totals(
        subtotal_minor=sum(int(it.line_total_minor) for it in live_items),
        discount_minor=bill.discount_minor,
        discount_type=bill.discount_type or "flat",
        discount_bps=bill.discount_bps or 0,
        service_charge_bps=config.service_charge_bps if config else 0,
        tax_components=list(config.tax_components or []) if config else [],
        tax_inclusive=bool(config.tax_inclusive) if config else False,
        rounding_mode=config.rounding_mode if config and config.rounding_mode else "none",
    )
    now = _utcnow()
    bill.subtotal_minor = totals["subtotal_minor"]
    bill.discount_minor = totals["discount_minor"]
    bill.service_charge_minor = totals["service_charge_minor"]
    bill.round_off_minor = totals["round_off_minor"]
    bill.tax_breakdown = totals["tax_breakdown"]
    bill.tax_total_minor = totals["tax_total_minor"]
    bill.grand_total_minor = totals["grand_total_minor"]
    bill.receipt_snapshot = _build_receipt_snapshot(
        restaurant=restaurant,
        config=config,
        order=order,
        live_items=live_items,
        totals=totals,
        discount_reason=bill.discount_reason,
        tax_inclusive=bool(config.tax_inclusive) if config else False,
        bill_number=bill.bill_number,
        finalized_at=now,
        customer_name=bill.customer_name,
        cashier_email=actor_email,
    )
    bill.status = BillStatus.FINALIZED.value
    bill.finalized_at = now
    bill.finalized_by = actor_email
    bill.version = (bill.version or 1) + 1
    bill.updated_at = now
    session.add(
        AuditLog(
            restaurant_id=restaurant_id,
            action="bill_finalized",
            actor=actor_email,
            details={"bill_id": str(bill.id), "bill_number": bill.bill_number, "grand_total_minor": bill.grand_total_minor},
        )
    )
    session.flush()
    return bill


def ensure_finalized_bill_for_order(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    order_id: uuid.UUID,
    actor_email: str,
) -> Bill | None:
    """Ensure a finalized Bill exists for an order being closed.

    - Returns None for missing, rejected, or itemless orders.
    - If a draft Bill exists, finalizes it (locking snapshot, taxes, and totals).
    - If a finalized/partially_paid/paid/refunded Bill already exists, returns it untouched
      (preserving existing discounts, splits, payments, and frozen receipt snapshot).
    - Otherwise generates a new finalized Bill using RestaurantBillingConfig.
    """
    _acquire_billing_lock(session, restaurant_id)

    order = session.scalar(
        select(Order)
        .options(selectinload(Order.items))
        .where(Order.id == order_id, Order.restaurant_id == restaurant_id)
    )
    if order is None or order.status == "rejected":
        return None
    live_items = [it for it in order.items if it.status != "rejected"]
    if not live_items:
        return None

    existing = session.scalar(
        select(Bill)
        .options(selectinload(Bill.payments), selectinload(Bill.refunds))
        .where(
            Bill.restaurant_id == restaurant_id,
            Bill.order_id == order_id,
            Bill.status != BillStatus.VOID.value,
        )
    )
    if existing is not None:
        if existing.status == BillStatus.DRAFT.value:
            return finalize_draft_bill(
                session,
                restaurant_id=restaurant_id,
                bill_id=existing.id,
                actor_email=actor_email,
            )
        return existing

    bill, _ = generate_bill_for_order(
        session,
        restaurant_id=restaurant_id,
        order_id=order_id,
        actor_email=actor_email,
        as_draft=False,
    )
    return bill


def compute_bill_split(
    *,
    bill: Bill,
    mode: str,
    num_ways: int | None = None,
    groups: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Compute exact integer minor-unit equal or by-item split shares summing to grand_total_minor."""
    total = int(bill.grand_total_minor)
    snap_items = list((bill.receipt_snapshot or {}).get("items") or [])

    if mode == "equal":
        if num_ways is None or int(num_ways) < 2 or int(num_ways) > 20:
            raise BillingValidationError("num_ways must be between 2 and 20 for equal split.")
        n = int(num_ways)
        base = total // n
        rem = total % n
        shares = [
            {"label": f"Guest {i + 1}", "amount_minor": base + (1 if i < rem else 0), "item_names": []}
            for i in range(n)
        ]
        return {"mode": "equal", "num_ways": n, "total_minor": total, "shares": shares}

    if mode == "by_item":
        if not groups or len(groups) < 2:
            raise BillingValidationError("Provide at least 2 groups for by-item split.")
        if not snap_items:
            raise BillingValidationError("Bill has no items to split.")
        assigned: set[int] = set()
        group_subtotals: list[tuple[str, int, list[str]]] = []
        for idx, g in enumerate(groups):
            label = str(g.get("label") or f"Guest {idx + 1}").strip()[:64]
            indices = g.get("item_indices") or []
            if not isinstance(indices, list) or not indices:
                raise BillingValidationError(f"Group '{label}' must include at least one item index.")
            g_sub = 0
            g_names: list[str] = []
            for raw_i in indices:
                i = int(raw_i)
                if i < 0 or i >= len(snap_items):
                    raise BillingValidationError(f"Item index {i} is out of range.")
                if i in assigned:
                    raise BillingValidationError(f"Item index {i} is assigned to more than one group.")
                assigned.add(i)
                item = snap_items[i]
                g_sub += int(item.get("line_total_minor") or 0)
                g_names.append(str(item.get("item_name") or "Item"))
            group_subtotals.append((label, g_sub, g_names))
        if len(assigned) != len(snap_items):
            raise BillingValidationError("Every bill item must be assigned to exactly one split group.")
        total_sub = sum(s for _, s, _ in group_subtotals)
        shares = []
        remaining = total
        for idx, (label, g_sub, g_names) in enumerate(group_subtotals):
            if idx == len(group_subtotals) - 1:
                amt = remaining
            elif total_sub > 0:
                amt = _round_half_up_div(total * g_sub, total_sub)
                remaining -= amt
            else:
                amt = 0
            shares.append({"label": label, "amount_minor": amt, "item_names": g_names})
        return {"mode": "by_item", "num_ways": len(shares), "total_minor": total, "shares": shares}

    raise BillingValidationError("mode must be 'equal' or 'by_item'.")


def apply_bill_split(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    bill_id: uuid.UUID,
    actor_email: str,
    mode: str,
    num_ways: int | None = None,
    groups: list[dict[str, Any]] | None = None,
) -> Bill:
    """Persist an informational equal or by-item split breakdown on a bill (no payments created)."""
    _acquire_billing_lock(session, restaurant_id)
    bill = _load_bill_for_update(session, restaurant_id=restaurant_id, bill_id=bill_id)
    if bill.status == BillStatus.VOID.value:
        raise BillingConflictError("Cannot split a voided bill.")
    split = compute_bill_split(bill=bill, mode=mode, num_ways=num_ways, groups=groups)
    bill.split_config = split
    bill.version = (bill.version or 1) + 1
    bill.updated_at = _utcnow()
    session.add(
        AuditLog(
            restaurant_id=restaurant_id,
            action="bill_split_configured",
            actor=actor_email,
            details={"bill_id": str(bill.id), "bill_number": bill.bill_number, "mode": mode, "num_ways": split["num_ways"]},
        )
    )
    session.flush()
    return bill


def record_bill_payment(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    bill_id: uuid.UUID,
    method: str,
    amount_minor: int,
    actor_user_id: uuid.UUID | None,
    actor_email: str,
    reference_code: str | None = None,
    notes: str | None = None,
    client_request_id: str | None = None,
) -> tuple[Bill, PaymentRecord, bool]:
    """Record an offline Cash, UPI, Card POS, or Other payment against a bill atomically.

    Returns (bill, payment_record, created). Idempotent on client_request_id.
    """
    _acquire_billing_lock(session, restaurant_id)

    clean_req_id = (
        client_request_id.strip() if client_request_id and client_request_id.strip() else None
    )
    if clean_req_id:
        existing_payment = session.scalar(
            select(PaymentRecord).where(
                PaymentRecord.restaurant_id == restaurant_id,
                PaymentRecord.client_request_id == clean_req_id,
            )
        )
        if existing_payment is not None:
            if existing_payment.bill_id != bill_id:
                raise BillingConflictError("Idempotency key was already used for a different bill.")
            bill = _load_bill_for_update(session, restaurant_id=restaurant_id, bill_id=bill_id)
            return bill, existing_payment, False

    bill = _load_bill_for_update(session, restaurant_id=restaurant_id, bill_id=bill_id)
    parsed_method = validate_payment_submission(
        bill_status=bill.status,
        grand_total_minor=bill.grand_total_minor,
        net_paid_minor=bill.paid_minor,
        amount_minor=amount_minor,
        method=method,
    )

    now = _utcnow()
    clean_ref = reference_code.strip() if reference_code and reference_code.strip() else None
    clean_notes = notes.strip() if notes and notes.strip() else None

    payment = PaymentRecord(
        restaurant_id=restaurant_id,
        bill_id=bill.id,
        method=parsed_method.value,
        status=PaymentStatus.RECORDED.value,
        amount_minor=amount_minor,
        reference_code=clean_ref,
        notes=clean_notes,
        client_request_id=clean_req_id,
        recorded_by=actor_user_id,
        recorded_by_email=actor_email,
        recorded_at=now,
        updated_at=now,
    )
    session.add(payment)
    session.flush()

    bill.payments.append(payment)
    gross_paid = sum(
        p.amount_minor for p in bill.payments if p.status != PaymentStatus.VOIDED.value
    )
    total_refunded = sum(r.amount_minor for r in bill.refunds)
    bill.paid_minor = max(0, gross_paid - total_refunded)
    bill.refunded_minor = total_refunded
    bill.status = derive_bill_status(
        current_status=bill.status,
        grand_total_minor=bill.grand_total_minor,
        gross_paid_minor=gross_paid,
        refunded_minor=total_refunded,
    ).value
    bill.version = (bill.version or 1) + 1
    bill.updated_at = now

    session.add(
        AuditLog(
            restaurant_id=restaurant_id,
            action="payment_recorded",
            actor=actor_email,
            details={
                "bill_id": str(bill.id),
                "bill_number": bill.bill_number,
                "payment_id": str(payment.id),
                "method": payment.method,
                "amount_minor": payment.amount_minor,
                "reference_code": payment.reference_code,
                "bill_status": bill.status,
                "paid_minor": bill.paid_minor,
            },
        )
    )
    session.flush()
    return bill, payment, True


def refund_bill_payment(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    bill_id: uuid.UUID,
    payment_record_id: uuid.UUID,
    amount_minor: int,
    reason: str,
    actor_user_id: uuid.UUID | None,
    actor_email: str,
    method: str | None = None,
    client_request_id: str | None = None,
) -> tuple[Bill, RefundRecord, bool]:
    """Record an auditable full or partial refund while preserving the original PaymentRecord."""
    _acquire_billing_lock(session, restaurant_id)

    clean_req_id = (
        client_request_id.strip() if client_request_id and client_request_id.strip() else None
    )
    if clean_req_id:
        existing_refund = session.scalar(
            select(RefundRecord).where(
                RefundRecord.restaurant_id == restaurant_id,
                RefundRecord.client_request_id == clean_req_id,
            )
        )
        if existing_refund is not None:
            if existing_refund.bill_id != bill_id:
                raise BillingConflictError("Idempotency key was already used for a different bill.")
            bill = _load_bill_for_update(session, restaurant_id=restaurant_id, bill_id=bill_id)
            return bill, existing_refund, False

    bill = _load_bill_for_update(session, restaurant_id=restaurant_id, bill_id=bill_id)
    payment = next((p for p in bill.payments if p.id == payment_record_id), None)
    if payment is None:
        raise BillingNotFoundError("Payment record not found on this bill.")

    already_refunded = sum(
        r.amount_minor for r in bill.refunds if r.payment_record_id == payment.id
    )
    validate_refund_submission(
        payment_status=payment.status,
        payment_amount_minor=payment.amount_minor,
        already_refunded_for_payment=already_refunded,
        amount_minor=amount_minor,
        reason=reason,
    )

    refund_method = payment.method
    if method is not None:
        try:
            refund_method = PaymentMethod(method).value
        except ValueError as exc:
            raise BillingValidationError(f"Unsupported refund method '{method}'.") from exc

    now = _utcnow()
    refund = RefundRecord(
        restaurant_id=restaurant_id,
        bill_id=bill.id,
        payment_record_id=payment.id,
        method=refund_method,
        amount_minor=amount_minor,
        reason=reason.strip(),
        client_request_id=clean_req_id,
        actor_user_id=actor_user_id,
        actor_email=actor_email,
        created_at=now,
    )
    session.add(refund)
    session.flush()
    bill.refunds.append(refund)

    new_payment_refunded = already_refunded + amount_minor
    if new_payment_refunded >= payment.amount_minor:
        payment.status = PaymentStatus.REFUNDED.value
        payment.updated_at = now

    gross_paid = sum(
        p.amount_minor for p in bill.payments if p.status != PaymentStatus.VOIDED.value
    )
    total_refunded = sum(r.amount_minor for r in bill.refunds)
    bill.paid_minor = max(0, gross_paid - total_refunded)
    bill.refunded_minor = total_refunded
    bill.status = derive_bill_status(
        current_status=bill.status,
        grand_total_minor=bill.grand_total_minor,
        gross_paid_minor=gross_paid,
        refunded_minor=total_refunded,
    ).value
    bill.version = (bill.version or 1) + 1
    bill.updated_at = now

    session.add(
        AuditLog(
            restaurant_id=restaurant_id,
            action="payment_refunded",
            actor=actor_email,
            details={
                "bill_id": str(bill.id),
                "bill_number": bill.bill_number,
                "payment_id": str(payment.id),
                "refund_id": str(refund.id),
                "amount_minor": refund.amount_minor,
                "method": refund.method,
                "reason": refund.reason,
                "bill_status": bill.status,
            },
        )
    )
    session.flush()
    return bill, refund, True


def void_bill(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    bill_id: uuid.UUID,
    actor_email: str,
    reason: str | None = None,
) -> Bill:
    _acquire_billing_lock(session, restaurant_id)
    bill = _load_bill_for_update(session, restaurant_id=restaurant_id, bill_id=bill_id)
    if bill.status == BillStatus.VOID.value:
        return bill
    if any(p.status == PaymentStatus.RECORDED.value for p in bill.payments):
        raise BillingConflictError(
            "Cannot void a bill that has recorded payments. Refund payments first."
        )
    now = _utcnow()
    bill.status = BillStatus.VOID.value
    bill.voided_at = now
    bill.voided_by = actor_email
    bill.void_reason = reason.strip() if reason and reason.strip() else None
    bill.version = (bill.version or 1) + 1
    bill.updated_at = now
    session.add(
        AuditLog(
            restaurant_id=restaurant_id,
            action="bill_voided",
            actor=actor_email,
            details={"bill_id": str(bill.id), "bill_number": bill.bill_number, "reason": bill.void_reason},
        )
    )
    session.flush()
    return bill


def serialize_bill_detail(bill: Bill) -> dict[str, Any]:
    refunded_by_payment: dict[uuid.UUID, int] = {}
    for r in bill.refunds:
        refunded_by_payment[r.payment_record_id] = (
            refunded_by_payment.get(r.payment_record_id, 0) + r.amount_minor
        )

    outstanding = (
        0
        if bill.status in {BillStatus.VOID.value, BillStatus.REFUNDED.value}
        else max(0, bill.grand_total_minor - bill.paid_minor)
    )
    snapshot = bill.receipt_snapshot or {}
    return {
        "id": str(bill.id),
        "restaurant_id": str(bill.restaurant_id),
        "order_id": str(bill.order_id),
        "order_number": snapshot.get("order_number", ""),
        "table_number": snapshot.get("table_number", ""),
        "bill_number": bill.bill_number,
        "status": bill.status,
        "currency": bill.currency,
        "subtotal_minor": bill.subtotal_minor,
        "discount_type": bill.discount_type or "flat",
        "discount_bps": int(bill.discount_bps or 0),
        "discount_minor": bill.discount_minor,
        "discount_reason": bill.discount_reason,
        "service_charge_minor": bill.service_charge_minor,
        "round_off_minor": int(bill.round_off_minor or 0),
        "tax_breakdown": list(bill.tax_breakdown or []),
        "tax_total_minor": bill.tax_total_minor,
        "grand_total_minor": bill.grand_total_minor,
        "paid_minor": bill.paid_minor,
        "refunded_minor": bill.refunded_minor,
        "outstanding_minor": outstanding,
        "customer_name": bill.customer_name,
        "split_config": bill.split_config,
        "receipt_snapshot": snapshot,
        "version": bill.version,
        "created_by": bill.created_by,
        "finalized_at": bill.finalized_at.isoformat() if bill.finalized_at else None,
        "finalized_by": bill.finalized_by,
        "voided_at": bill.voided_at.isoformat() if bill.voided_at else None,
        "voided_by": bill.voided_by,
        "void_reason": bill.void_reason,
        "created_at": bill.created_at.isoformat(),
        "updated_at": bill.updated_at.isoformat(),
        "payments": [
            {
                "id": str(p.id),
                "restaurant_id": str(p.restaurant_id),
                "bill_id": str(p.bill_id),
                "method": p.method,
                "status": p.status,
                "amount_minor": p.amount_minor,
                "refunded_amount_minor": refunded_by_payment.get(p.id, 0),
                "refundable_minor": (
                    0
                    if p.status == PaymentStatus.VOIDED.value
                    else max(0, p.amount_minor - refunded_by_payment.get(p.id, 0))
                ),
                "reference_code": p.reference_code,
                "notes": p.notes,
                "recorded_by": str(p.recorded_by) if p.recorded_by else None,
                "recorded_by_email": p.recorded_by_email,
                "recorded_at": p.recorded_at.isoformat(),
                "updated_at": p.updated_at.isoformat(),
            }
            for p in bill.payments
        ],
        "refunds": [
            {
                "id": str(r.id),
                "restaurant_id": str(r.restaurant_id),
                "bill_id": str(r.bill_id),
                "payment_record_id": str(r.payment_record_id),
                "method": r.method,
                "amount_minor": r.amount_minor,
                "reason": r.reason,
                "actor_email": r.actor_email,
                "created_at": r.created_at.isoformat(),
            }
            for r in bill.refunds
        ],
    }


def get_bill_detail(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    bill_id: uuid.UUID,
) -> Bill:
    bill = session.scalar(
        select(Bill)
        .options(selectinload(Bill.payments), selectinload(Bill.refunds))
        .where(Bill.id == bill_id, Bill.restaurant_id == restaurant_id)
    )
    if bill is None:
        raise BillingNotFoundError("Bill not found for this restaurant.")
    return bill


def list_bills_and_summary(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    status_filter: str | None = None,
    method_filter: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    limit: int = 200,
) -> dict[str, Any]:
    stmt = (
        select(Bill)
        .options(selectinload(Bill.payments), selectinload(Bill.refunds))
        .where(Bill.restaurant_id == restaurant_id)
    )
    if date_from is not None:
        stmt = stmt.where(Bill.created_at >= date_from)
    if date_to is not None:
        stmt = stmt.where(Bill.created_at <= date_to)
    if status_filter:
        if status_filter == "unpaid":
            stmt = stmt.where(Bill.status.in_([BillStatus.DRAFT.value, BillStatus.FINALIZED.value]))
        else:
            stmt = stmt.where(Bill.status == status_filter)
    if method_filter:
        stmt = stmt.where(
            Bill.id.in_(
                select(PaymentRecord.bill_id).where(
                    PaymentRecord.restaurant_id == restaurant_id,
                    PaymentRecord.method == method_filter,
                    PaymentRecord.status != PaymentStatus.VOIDED.value,
                )
            )
        )

    bills = list(
        session.scalars(stmt.order_by(Bill.created_at.desc()).limit(max(1, min(limit, 500)))).all()
    )

    collections_by_method = {
        PaymentMethod.CASH.value: 0,
        PaymentMethod.UPI_OFFLINE.value: 0,
        PaymentMethod.CARD_POS.value: 0,
        PaymentMethod.OTHER.value: 0,
    }
    total_collections_minor = 0
    paid_bills = 0
    partially_paid_bills = 0
    unpaid_bills = 0
    refunded_bills = 0

    for bill in bills:
        if bill.status == BillStatus.PAID.value:
            paid_bills += 1
        elif bill.status == BillStatus.PARTIALLY_PAID.value:
            partially_paid_bills += 1
        elif bill.status in {BillStatus.DRAFT.value, BillStatus.FINALIZED.value}:
            unpaid_bills += 1
        elif bill.status == BillStatus.REFUNDED.value:
            refunded_bills += 1

        refunded_for_payment: dict[uuid.UUID, int] = {}
        for r in bill.refunds:
            refunded_for_payment[r.payment_record_id] = (
                refunded_for_payment.get(r.payment_record_id, 0) + r.amount_minor
            )
        for p in bill.payments:
            if p.status == PaymentStatus.VOIDED.value:
                continue
            net = max(0, p.amount_minor - refunded_for_payment.get(p.id, 0))
            collections_by_method[p.method] = collections_by_method.get(p.method, 0) + net
            total_collections_minor += net

    return {
        "summary": {
            "total_bills": len(bills),
            "paid_bills": paid_bills,
            "partially_paid_bills": partially_paid_bills,
            "unpaid_bills": unpaid_bills,
            "refunded_bills": refunded_bills,
            "total_collections_minor": total_collections_minor,
            "collections_by_method": collections_by_method,
        },
        "bills": [serialize_bill_detail(b) for b in bills],
    }
