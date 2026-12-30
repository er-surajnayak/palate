"""Structured Pydantic schemas for immutable POS receipts and price-free KOT tickets."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ReceiptRestaurantInfo(BaseModel):
    name: str
    legal_name: str
    slug: str | None = None
    address: str | None = None
    city: str | None = None
    state: str | None = None
    pin_code: str | None = None
    country: str | None = None
    phone: str | None = None
    website: str | None = None
    gstin: str | None = None
    tagline: str | None = None
    receipt_header: str | None = None
    receipt_footer: str | None = "Thank you for dining with us!"
    receipt_terms: str | None = None
    receipt_return_message: str | None = None
    has_logo: bool = False
    logo_url: str | None = None


class ReceiptLineItem(BaseModel):
    item_name: str
    quantity: int
    unit_price_minor: int
    line_total_minor: int
    variant_label: str | None = None
    addon_labels: list[str] = Field(default_factory=list)
    combo_labels: list[str] = Field(default_factory=list)
    specifications: str | None = None


class ReceiptTaxLine(BaseModel):
    name: str
    bps: int
    amount_minor: int


class ReceiptPaymentLine(BaseModel):
    method: str
    method_label: str
    amount_minor: int
    reference_code: str | None = None
    status: str = "recorded"
    recorded_at: str


class ReceiptSplitShare(BaseModel):
    label: str
    amount_minor: int
    item_names: list[str] = Field(default_factory=list)


class ReceiptUpiPayment(BaseModel):
    """Direct-to-owner UPI details for a session-scoped bill/receipt.

    Present only when the owner enabled ``accept_upi_payments`` and set a
    UPI ID. The guest pays the restaurant directly; Palate does not process
    or verify the payment. Never included in public menu payloads.
    """

    upi_id: str
    payee_name: str | None = None
    amount_minor: int
    currency: str = "INR"


class ReceiptDocument(BaseModel):
    bill_id: str
    bill_number: str
    order_id: str
    order_number: str
    bill_status: str
    bill_status_label: str
    table_number: str
    customer_name: str | None = None
    cashier_email: str | None = None
    branch_label: str | None = None
    currency: str = "INR"
    timezone: str = "Asia/Kolkata"
    display_date: str
    display_time: str
    finalized_at: str | None = None
    is_draft: bool = False
    tax_inclusive: bool = False
    restaurant: ReceiptRestaurantInfo
    items: list[ReceiptLineItem] = Field(default_factory=list)
    subtotal_minor: int = 0
    discount_type: str = "flat"
    discount_bps: int = 0
    discount_minor: int = 0
    discount_reason: str | None = None
    service_charge_minor: int = 0
    tax_breakdown: list[ReceiptTaxLine] = Field(default_factory=list)
    tax_total_minor: int = 0
    round_off_minor: int = 0
    grand_total_minor: int = 0
    has_payment_records: bool = False
    paid_minor: int = 0
    refunded_minor: int = 0
    outstanding_minor: int = 0
    payments: list[ReceiptPaymentLine] = Field(default_factory=list)
    split_mode: str | None = None
    split_shares: list[ReceiptSplitShare] = Field(default_factory=list)
    receipt_qr_url: str | None = None
    upi_payment: ReceiptUpiPayment | None = None


class KotLineItem(BaseModel):
    """STRICT kitchen ticket item: zero price, tax, currency, or payment fields."""

    item_name: str
    quantity: int
    variant_label: str | None = None
    addon_labels: list[str] = Field(default_factory=list)
    combo_labels: list[str] = Field(default_factory=list)
    specifications: str | None = None
    status: str = "pending"


class KotDocument(BaseModel):
    """STRICT Kitchen Order Ticket: zero price, total, currency, tax, or payment fields."""

    order_id: str
    order_number: str
    table_number: str
    restaurant_name: str
    kot_header: str | None = None
    display_date: str
    display_time: str
    timezone: str = "Asia/Kolkata"
    customer_notes: str | None = None
    items: list[KotLineItem] = Field(default_factory=list)
