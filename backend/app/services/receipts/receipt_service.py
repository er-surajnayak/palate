"""Deterministic service converting finalized bill snapshots and orders into Receipt & KOT models."""

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from backend.app.db.models import Bill, Order, RestaurantBillingConfig
from backend.app.services.receipts.receipt_schema import (
    KotDocument,
    KotLineItem,
    ReceiptDocument,
    ReceiptLineItem,
    ReceiptPaymentLine,
    ReceiptRestaurantInfo,
    ReceiptSplitShare,
    ReceiptTaxLine,
    ReceiptUpiPayment,
)

_STATUS_LABELS = {
    "draft": "Draft Bill (Unfinalized)",
    "finalized": "Bill Finalized",
    "partially_paid": "Partially Paid",
    "paid": "Paid",
    "void": "Voided",
    "refunded": "Refunded",
}

_PAYMENT_METHOD_LABELS = {
    "cash": "Cash",
    "upi_offline": "UPI (Manually Verified)",
    "card_pos": "Card (External POS)",
    "other": "Other",
}

_CURRENCY_SYMBOL = {
    "INR": "₹",
    "USD": "$",
    "EUR": "€",
    "GBP": "£",
}

_CURRENCY_ASCII = {
    "INR": "Rs. ",
    "USD": "$",
    "EUR": "EUR ",
    "GBP": "GBP ",
}


def resolve_tz(tz_name: str | None) -> ZoneInfo:
    if tz_name:
        try:
            return ZoneInfo(tz_name)
        except ZoneInfoNotFoundError:
            pass
    try:
        return ZoneInfo("Asia/Kolkata")
    except ZoneInfoNotFoundError:
        return ZoneInfo("UTC")


def format_minor_decimal(minor: int, currency: str = "INR", *, ascii_symbol: bool = False) -> str:
    """Format integer minor units to exact 2-decimal string without floating-point math."""
    sign = "-" if minor < 0 else ""
    abs_val = abs(int(minor))
    major = abs_val // 100
    frac = abs_val % 100
    # Indian comma grouping for INR if >= 1,000
    major_str = str(major)
    if currency.upper() == "INR" and len(major_str) > 3:
        last3 = major_str[-3:]
        rest = major_str[:-3]
        groups: list[str] = []
        while len(rest) > 2:
            groups.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.insert(0, rest)
        major_str = ",".join(groups) + "," + last3
    else:
        major_str = f"{major:,}"
    sym_map = _CURRENCY_ASCII if ascii_symbol else _CURRENCY_SYMBOL
    sym = sym_map.get(currency.upper(), f"{currency.upper()} ")
    return f"{sign}{sym}{major_str}.{frac:02d}"


def _format_local_datetime(iso_or_dt: str | datetime | None, tz_name: str) -> tuple[str, str]:
    tz = resolve_tz(tz_name)
    dt: datetime | None = None
    if isinstance(iso_or_dt, datetime):
        dt = iso_or_dt
    elif isinstance(iso_or_dt, str) and iso_or_dt:
        raw = iso_or_dt[:-1] + "+00:00" if iso_or_dt.endswith("Z") else iso_or_dt
        try:
            dt = datetime.fromisoformat(raw)
        except ValueError:
            dt = None
    if dt is None:
        dt = datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    local_dt = dt.astimezone(tz)
    return local_dt.strftime("%d %b %Y"), local_dt.strftime("%I:%M %p")


def build_receipt_document(
    bill: Bill,
    *,
    menu_base_url: str | None = None,
    billing_config: RestaurantBillingConfig | None = None,
) -> ReceiptDocument:
    """Build a ReceiptDocument from bill.receipt_snapshot.

    ``billing_config`` is the live config, used only to attach direct-to-owner
    UPI payment details when the owner enabled them and a balance is due.
    Callers must only pass it for session/role-scoped receipt responses.
    """
    snap = bill.receipt_snapshot or {}
    rest_snap = snap.get("restaurant") or {}
    tz_name = str(snap.get("timezone") or "Asia/Kolkata")
    currency = str(snap.get("currency") or bill.currency or "INR")
    raw_time = snap.get("finalized_at") or (
        bill.finalized_at.isoformat() if bill.finalized_at else bill.created_at.isoformat()
    )
    display_date, display_time = _format_local_datetime(raw_time, tz_name)

    slug = rest_snap.get("slug")
    has_logo = bool(rest_snap.get("has_logo"))
    logo_url = f"/api/v1/public/restaurants/{slug}/assets/logo" if (has_logo and slug) else None
    receipt_qr_url: str | None = None
    if rest_snap.get("show_receipt_qr") and slug and menu_base_url:
        receipt_qr_url = f"{menu_base_url.rstrip('/')}/m/{slug}"

    restaurant = ReceiptRestaurantInfo(
        name=str(rest_snap.get("name") or "Restaurant"),
        legal_name=str(rest_snap.get("legal_name") or rest_snap.get("name") or "Restaurant"),
        slug=slug,
        address=rest_snap.get("address"),
        city=rest_snap.get("city"),
        state=rest_snap.get("state"),
        pin_code=rest_snap.get("pin_code"),
        country=rest_snap.get("country"),
        phone=rest_snap.get("phone"),
        website=rest_snap.get("website"),
        gstin=rest_snap.get("gstin"),
        tagline=rest_snap.get("tagline"),
        receipt_header=rest_snap.get("receipt_header"),
        receipt_footer=(
            rest_snap.get("receipt_footer")
            if rest_snap.get("receipt_footer") is not None
            else "Thank you for dining with us!"
        ),
        receipt_terms=rest_snap.get("receipt_terms"),
        receipt_return_message=rest_snap.get("receipt_return_message"),
        has_logo=has_logo,
        logo_url=logo_url,
    )

    items = [
        ReceiptLineItem(
            item_name=str(it.get("item_name") or "Item"),
            quantity=int(it.get("quantity") or 1),
            unit_price_minor=int(it.get("unit_price_minor") or 0),
            line_total_minor=int(it.get("line_total_minor") or 0),
            variant_label=it.get("variant_label"),
            addon_labels=list(it.get("addon_labels") or []),
            combo_labels=list(it.get("combo_labels") or []),
            specifications=it.get("specifications"),
        )
        for it in (snap.get("items") or [])
    ]

    tax_breakdown = [
        ReceiptTaxLine(
            name=str(t.get("name") or "Tax"),
            bps=int(t.get("bps") or 0),
            amount_minor=int(t.get("amount_minor") or 0),
        )
        for t in (snap.get("tax_breakdown") if snap.get("tax_breakdown") is not None else bill.tax_breakdown or [])
    ]

    # Payments are strictly omitted when no recorded payment rows exist (payments on hold).
    valid_payments = [p for p in (bill.payments or []) if p.status != "voided"]
    payment_lines = [
        ReceiptPaymentLine(
            method=p.method,
            method_label=_PAYMENT_METHOD_LABELS.get(p.method, p.method),
            amount_minor=int(p.amount_minor),
            reference_code=p.reference_code,
            status=p.status,
            recorded_at=p.recorded_at.isoformat(),
        )
        for p in valid_payments
    ]
    has_payment_records = len(payment_lines) > 0
    outstanding = (
        0
        if bill.status in {"void", "refunded"}
        else max(0, int(bill.grand_total_minor) - int(bill.paid_minor))
    )

    split_data = bill.split_config or {}
    split_mode = split_data.get("mode") if isinstance(split_data, dict) else None
    split_shares = [
        ReceiptSplitShare(
            label=str(s.get("label") or f"Share {idx + 1}"),
            amount_minor=int(s.get("amount_minor") or 0),
            item_names=list(s.get("item_names") or []),
        )
        for idx, s in enumerate((split_data.get("shares") or []) if isinstance(split_data, dict) else [])
    ]

    branch_label = rest_snap.get("city") or None

    upi_payment: ReceiptUpiPayment | None = None
    if (
        billing_config is not None
        and bool(billing_config.accept_upi_payments)
        and billing_config.upi_id
        and outstanding > 0
        and bill.status not in {"draft", "void", "refunded", "paid"}
    ):
        upi_payment = ReceiptUpiPayment(
            upi_id=billing_config.upi_id,
            payee_name=billing_config.upi_payee_name or restaurant.legal_name,
            amount_minor=outstanding,
            currency=currency,
        )

    return ReceiptDocument(
        bill_id=str(bill.id),
        bill_number=str(snap.get("bill_number") or bill.bill_number),
        order_id=str(snap.get("order_id") or bill.order_id),
        order_number=str(snap.get("order_number") or ""),
        bill_status=bill.status,
        bill_status_label=_STATUS_LABELS.get(bill.status, bill.status.replace("_", " ").title()),
        table_number=str(snap.get("table_number") or ""),
        customer_name=snap.get("customer_name") or bill.customer_name,
        cashier_email=snap.get("cashier_email") or bill.finalized_by or bill.created_by,
        branch_label=branch_label,
        currency=currency,
        timezone=tz_name,
        display_date=display_date,
        display_time=display_time,
        finalized_at=raw_time,
        is_draft=bill.status == "draft",
        tax_inclusive=bool(snap.get("tax_inclusive")),
        restaurant=restaurant,
        items=items,
        subtotal_minor=int(snap.get("subtotal_minor", bill.subtotal_minor)),
        discount_type=str(snap.get("discount_type") or bill.discount_type or "flat"),
        discount_bps=int(snap.get("discount_bps") if snap.get("discount_bps") is not None else bill.discount_bps or 0),
        discount_minor=int(snap.get("discount_minor", bill.discount_minor)),
        discount_reason=snap.get("discount_reason") or bill.discount_reason,
        service_charge_minor=int(snap.get("service_charge_minor", bill.service_charge_minor)),
        tax_breakdown=tax_breakdown,
        tax_total_minor=int(snap.get("tax_total_minor", bill.tax_total_minor)),
        round_off_minor=int(snap.get("round_off_minor") if snap.get("round_off_minor") is not None else bill.round_off_minor or 0),
        grand_total_minor=int(snap.get("grand_total_minor", bill.grand_total_minor)),
        has_payment_records=has_payment_records,
        paid_minor=int(bill.paid_minor) if has_payment_records else 0,
        refunded_minor=int(bill.refunded_minor) if has_payment_records else 0,
        outstanding_minor=outstanding if has_payment_records else 0,
        payments=payment_lines,
        split_mode=split_mode,
        split_shares=split_shares,
        receipt_qr_url=receipt_qr_url,
        upi_payment=upi_payment,
    )


def build_kot_document(
    order: Order,
    *,
    restaurant_name: str,
    kot_header: str | None = None,
    timezone_name: str = "Asia/Kolkata",
    include_rejected: bool = False,
) -> KotDocument:
    """Build a strictly price-free Kitchen Order Ticket document from an Order."""
    display_date, display_time = _format_local_datetime(order.created_at, timezone_name)
    items = [
        KotLineItem(
            item_name=it.item_name,
            quantity=int(it.quantity),
            variant_label=it.variant_label,
            addon_labels=list(it.addon_labels or []),
            combo_labels=list(it.combo_labels or []),
            specifications=it.specifications,
            status=it.status,
        )
        for it in (order.items or [])
        if include_rejected or it.status != "rejected"
    ]
    return KotDocument(
        order_id=str(order.id),
        order_number=order.order_number,
        table_number=order.table_number,
        restaurant_name=restaurant_name,
        kot_header=kot_header,
        display_date=display_date,
        display_time=display_time,
        timezone=timezone_name,
        customer_notes=order.customer_notes,
        items=items,
    )
