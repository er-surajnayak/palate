"""Deterministic POS-style receipt and price-free KOT generation package."""

from backend.app.services.receipts.receipt_pdf import (
    build_upi_pay_uri,
    render_kot_pdf,
    render_receipt_pdf,
)
from backend.app.services.receipts.receipt_renderer import render_kot_html, render_receipt_html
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
from backend.app.services.receipts.receipt_service import (
    build_kot_document,
    build_receipt_document,
    format_minor_decimal,
)

__all__ = [
    "KotDocument",
    "KotLineItem",
    "ReceiptDocument",
    "ReceiptLineItem",
    "ReceiptPaymentLine",
    "ReceiptRestaurantInfo",
    "ReceiptSplitShare",
    "ReceiptTaxLine",
    "ReceiptUpiPayment",
    "build_kot_document",
    "build_receipt_document",
    "build_upi_pay_uri",
    "format_minor_decimal",
    "render_kot_html",
    "render_kot_pdf",
    "render_receipt_html",
    "render_receipt_pdf",
]
