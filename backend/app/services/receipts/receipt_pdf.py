"""Deterministic code-level PDF rendering for POS receipts (A4/80mm/58mm) and price-free KOTs."""

from __future__ import annotations

import io
import re
import textwrap
from typing import Literal
from urllib.parse import quote_plus, urlencode

import pymupdf
import segno

from backend.app.services.receipts.receipt_schema import KotDocument, ReceiptDocument
from backend.app.services.receipts.receipt_service import format_minor_decimal

_UPI_ID_PATTERN = re.compile(r"^[a-zA-Z0-9._-]{2,}@[a-zA-Z]{2,}$")


def build_upi_pay_uri(doc: ReceiptDocument) -> str | None:
    """Build the direct-to-owner ``upi://pay`` URI for a receipt, or None.

    Mirrors ``frontend/src/lib/upi.ts`` (``buildUpiPayUri``) so the printed
    PDF QR and the guest receipt QR encode the identical payment request:
    payee UPI ID, payee name, balance-due amount, INR, bill-number note.
    Returns None unless the document carries gated ``upi_payment`` details
    (owner enabled direct UPI, balance due > 0) with a valid UPI ID.
    Palate never processes or verifies this payment.
    """
    upi = doc.upi_payment
    if upi is None or upi.amount_minor <= 0:
        return None
    upi_id = (upi.upi_id or "").strip()
    if not _UPI_ID_PATTERN.match(upi_id):
        return None
    amount = f"{upi.amount_minor // 100}.{upi.amount_minor % 100:02d}"
    params: list[tuple[str, str]] = [("pa", upi_id)]
    if upi.payee_name and upi.payee_name.strip():
        params.append(("pn", upi.payee_name.strip()))
    params.append(("am", amount))
    params.append(("cu", "INR"))
    note = f"Bill {doc.bill_number}".strip()[:80]
    if note:
        params.append(("tn", note))
    return f"upi://pay?{urlencode(params, quote_via=quote_plus)}"

_PAPER_WIDTH_PT = {
    "58mm": 164.4,
    "80mm": 226.8,
    "a4": 595.0,
}


def _wrap_lines(text: str, width_chars: int) -> list[str]:
    if not text:
        return []
    out: list[str] = []
    for para in str(text).splitlines():
        wrapped = textwrap.wrap(para.strip(), width=max(10, width_chars), break_long_words=True)
        out.extend(wrapped or [""])
    return out


def _make_qr_png(url: str) -> bytes:
    qr = segno.make(url, error="m")
    buf = io.BytesIO()
    qr.save(buf, kind="png", scale=4, border=2, dark="#111111", light="#FFFFFF")
    return buf.getvalue()


def _estimate_receipt_height(
    doc: ReceiptDocument,
    *,
    paper: Literal["a4", "80mm", "58mm"],
    has_logo: bool,
) -> float:
    if paper == "a4":
        return 842.0
    name_chars = 18 if paper == "58mm" else 26
    y = 28.0
    if has_logo:
        y += 42.0
    rest = doc.restaurant
    y += 16.0 * max(1, len(_wrap_lines(rest.legal_name, name_chars)))
    for field in [
        rest.tagline,
        ", ".join(p for p in [rest.address, rest.city, rest.state, rest.pin_code] if p),
        f"Tel: {rest.phone}" if rest.phone else None,
        f"GSTIN: {rest.gstin}" if rest.gstin else None,
        rest.receipt_header,
    ]:
        if field:
            y += 10.5 * len(_wrap_lines(field, name_chars + 10))
    y += 66.0  # rule + metadata
    for it in doc.items:
        y += 11.0 * max(1, len(_wrap_lines(it.item_name, name_chars - 5)))
        mods = [m for m in [it.variant_label, *it.addon_labels, *it.combo_labels] if m]
        if mods:
            y += 9.5 * len(_wrap_lines(" · ".join(mods), name_chars))
        if it.specifications:
            y += 9.5 * len(_wrap_lines(f"Note: {it.specifications}", name_chars))
        y += 4.0
    y += 42.0  # subtotal + grand total
    if doc.discount_minor > 0:
        y += 12.0
    if doc.service_charge_minor > 0:
        y += 12.0
    y += 12.0 * len(doc.tax_breakdown)
    if doc.round_off_minor != 0:
        y += 12.0
    y += 28.0
    if doc.has_payment_records:
        y += 26.0 + 14.0 * len(doc.payments)
    if doc.split_shares:
        y += 22.0 + 12.0 * len(doc.split_shares)
    for footer in [rest.receipt_footer, rest.receipt_return_message, rest.receipt_terms, rest.website]:
        if footer:
            y += 10.5 * len(_wrap_lines(footer, name_chars + 10))
    if build_upi_pay_uri(doc):
        # Label + amount + QR + UPI ID + payee + guidance lines.
        y += 148.0
    if doc.receipt_qr_url:
        y += 86.0
    return max(260.0, y + 36.0)


def render_receipt_pdf(
    doc: ReceiptDocument,
    *,
    paper: Literal["a4", "80mm", "58mm"] = "80mm",
    logo_bytes: bytes | None = None,
) -> bytes:
    """Render a crisp, deterministic POS-style receipt PDF using PyMuPDF (ASCII-safe Rs. for INR)."""
    width = _PAPER_WIDTH_PT[paper]
    margin = 44.0 if paper == "a4" else 10.0
    content_w = width - 2 * margin
    base_fs = 10.0 if paper == "a4" else (7.2 if paper == "58mm" else 8.0)
    small_fs = max(6.2, base_fs - 1.2)
    title_fs = 15.0 if paper == "a4" else (10.5 if paper == "58mm" else 11.8)
    name_chars = 52 if paper == "a4" else (18 if paper == "58mm" else 25)
    meta_chars = 72 if paper == "a4" else (27 if paper == "58mm" else 36)

    valid_logo = bool(logo_bytes)
    height = _estimate_receipt_height(doc, paper=paper, has_logo=valid_logo)

    pdf = pymupdf.open()
    page = pdf.new_page(width=width, height=height)
    black = (0.07, 0.06, 0.06)
    muted = (0.35, 0.33, 0.31)
    y = 32.0 if paper == "a4" else 14.0

    def draw_dashed_rule(cur_y: float) -> float:
        page.draw_line(
            pymupdf.Point(margin, cur_y),
            pymupdf.Point(width - margin, cur_y),
            color=muted,
            width=0.6,
            dashes="[2 2] 0",
        )
        return cur_y + (9.0 if paper == "a4" else 7.0)

    def draw_centered(text: str, cur_y: float, fs: float, font: str = "helv", color=black, max_chars: int = meta_chars) -> float:
        line_h = fs * 1.35
        for line in _wrap_lines(text, max_chars):
            tw = pymupdf.get_text_length(line, fontname=font, fontsize=fs)
            tx = max(margin, (width - tw) / 2.0)
            page.insert_text(pymupdf.Point(tx, cur_y + fs), line, fontsize=fs, fontname=font, color=color)
            cur_y += line_h
        return cur_y

    def draw_right(text: str, cur_y: float, fs: float, font: str = "helv", color=black) -> None:
        tw = pymupdf.get_text_length(text, fontname=font, fontsize=fs)
        tx = max(margin, width - margin - tw)
        page.insert_text(pymupdf.Point(tx, cur_y + fs), text, fontsize=fs, fontname=font, color=color)

    def draw_kv(left: str, right: str, cur_y: float, fs: float = base_fs, font: str = "helv", color=black) -> float:
        line_h = fs * 1.4
        page.insert_text(pymupdf.Point(margin, cur_y + fs), left, fontsize=fs, fontname=font, color=color)
        if right:
            draw_right(right, cur_y, fs=fs, font=font, color=color)
        return cur_y + line_h

    def fmt(minor: int) -> str:
        return format_minor_decimal(minor, doc.currency, ascii_symbol=True)

    # Optional centered restaurant logo (gracefully skipped on invalid bytes)
    if logo_bytes:
        try:
            logo_size = 48.0 if paper == "a4" else 34.0
            lx = (width - logo_size) / 2
            page.insert_image(pymupdf.Rect(lx, y, lx + logo_size, y + logo_size), stream=logo_bytes)
            y += logo_size + 6.0
        except Exception:
            pass

    rest = doc.restaurant
    y = draw_centered(rest.legal_name.upper(), y, title_fs, font="hebo", max_chars=name_chars)
    if rest.tagline:
        y = draw_centered(rest.tagline, y, small_fs, color=muted)
    loc = ", ".join(p for p in [rest.address, rest.city, rest.state, rest.pin_code] if p)
    if loc:
        y = draw_centered(loc, y, small_fs, color=muted)
    if rest.phone:
        y = draw_centered(f"Tel: {rest.phone}", y, small_fs, color=muted)
    if rest.gstin:
        y = draw_centered(f"GSTIN: {rest.gstin}", y, small_fs, font="hebo", color=black)
    if rest.receipt_header:
        y = draw_centered(rest.receipt_header, y, small_fs, color=muted)

    y += 4.0
    y = draw_dashed_rule(y)

    # Transaction details
    y = draw_kv(f"Bill: {doc.bill_number}", f"Order: {doc.order_number}", y, fs=small_fs)
    y = draw_kv(f"Date: {doc.display_date}", f"Time: {doc.display_time}", y, fs=small_fs)
    right_guest = f"Guest: {doc.customer_name}" if doc.customer_name else (f"Cashier: {doc.cashier_email.split('@')[0]}" if doc.cashier_email else "")
    y = draw_kv(f"Table: {doc.table_number}", right_guest, y, fs=small_fs)
    y += 3.0
    y = draw_dashed_rule(y)

    # Item table header
    qty_center_x = margin + content_w * (0.64 if paper != "58mm" else 0.57)
    page.insert_text(pymupdf.Point(margin, y + small_fs), "ITEM", fontsize=small_fs, fontname="hebo", color=muted)
    qtw = pymupdf.get_text_length("QTY", fontname="hebo", fontsize=small_fs)
    page.insert_text(pymupdf.Point(qty_center_x - qtw / 2.0, y + small_fs), "QTY", fontsize=small_fs, fontname="hebo", color=muted)
    draw_right("AMOUNT", y, fs=small_fs, font="hebo", color=muted)
    y += small_fs * 1.5
    y = draw_dashed_rule(y)

    # Ordered items with full wrapping
    item_chars = 42 if paper == "a4" else (14 if paper == "58mm" else 20)
    for it in doc.items:
        lines = _wrap_lines(it.item_name, item_chars)
        first_y = y
        for idx, line in enumerate(lines):
            page.insert_text(pymupdf.Point(margin, y + base_fs), line, fontsize=base_fs, fontname="hebo" if idx == 0 else "helv", color=black)
            if idx == 0:
                q_str = str(it.quantity)
                q_w = pymupdf.get_text_length(q_str, fontname="helv", fontsize=base_fs)
                page.insert_text(pymupdf.Point(qty_center_x - q_w / 2.0, first_y + base_fs), q_str, fontsize=base_fs, fontname="helv", color=black)
                draw_right(fmt(it.line_total_minor), first_y, fs=base_fs, font="helv", color=black)
            y += base_fs * 1.3
        mods = [m for m in [it.variant_label, *it.addon_labels, *it.combo_labels] if m]
        if mods:
            for ml in _wrap_lines(" · ".join(mods), item_chars + 4):
                page.insert_text(pymupdf.Point(margin + 4, y + small_fs), ml, fontsize=small_fs, fontname="helv", color=muted)
                y += small_fs * 1.22
        if it.specifications:
            for sl in _wrap_lines(f"Note: {it.specifications}", item_chars + 4):
                page.insert_text(pymupdf.Point(margin + 4, y + small_fs), sl, fontsize=small_fs, fontname="helv", color=muted)
                y += small_fs * 1.22
        y += 3.0

    y = draw_dashed_rule(y)

    # Financial summary
    y = draw_kv("Subtotal", fmt(doc.subtotal_minor), y, fs=base_fs)
    if doc.discount_minor > 0:
        label = f"Discount ({doc.discount_reason})" if doc.discount_reason else "Discount"
        y = draw_kv(label[:26], f"-{fmt(doc.discount_minor)}", y, fs=base_fs)
    if doc.service_charge_minor > 0:
        y = draw_kv("Service Charge", fmt(doc.service_charge_minor), y, fs=base_fs)
    for t in doc.tax_breakdown:
        incl = " incl." if doc.tax_inclusive else ""
        y = draw_kv(f"{t.name} ({t.bps / 100:.2f}%{incl})", fmt(t.amount_minor), y, fs=base_fs)
    if doc.round_off_minor != 0:
        sign_prefix = "+" if doc.round_off_minor > 0 else ""
        y = draw_kv("Round-off", f"{sign_prefix}{fmt(doc.round_off_minor)}", y, fs=base_fs)

    y += 2.0
    page.draw_line(pymupdf.Point(margin, y), pymupdf.Point(width - margin, y), color=black, width=0.9)
    y += 4.0
    y = draw_kv("GRAND TOTAL", fmt(doc.grand_total_minor), y, fs=base_fs + 1.5, font="hebo")
    y += 2.0
    page.draw_line(pymupdf.Point(margin, y), pymupdf.Point(width - margin, y), color=black, width=0.9)
    y += 6.0

    # Payment information — ONLY when actual payment records exist
    if doc.has_payment_records:
        y = draw_centered("PAYMENT RECORDS", y, small_fs, font="hebo", color=muted)
        for p in doc.payments:
            label = p.method_label
            if p.reference_code:
                label = f"{label} ({p.reference_code})"
            y = draw_kv(label[:28], fmt(p.amount_minor), y, fs=small_fs)
        y = draw_kv("Amount Paid", fmt(doc.paid_minor), y, fs=small_fs, font="hebo")
        y = draw_kv("Balance Due", fmt(doc.outstanding_minor), y, fs=small_fs)
    else:
        y = draw_centered(f"STATUS: {doc.bill_status_label.upper()}", y, small_fs, font="hebo", color=black)

    # Optional split summary
    if doc.split_shares:
        y += 3.0
        y = draw_dashed_rule(y)
        y = draw_centered(f"SPLIT SUMMARY ({(doc.split_mode or 'split').upper()})", y, small_fs, font="hebo", color=muted)
        for s in doc.split_shares:
            y = draw_kv(s.label[:24], fmt(s.amount_minor), y, fs=small_fs)

    # Direct-to-owner UPI payment QR — only when the gated upi_payment
    # details are present (owner enabled it, balance due > 0). The guest
    # pays the restaurant directly; staff verify and record the payment.
    upi_uri = build_upi_pay_uri(doc)
    if upi_uri and doc.upi_payment is not None:
        y += 4.0
        y = draw_dashed_rule(y)
        y = draw_centered("PAY VIA UPI", y, small_fs, font="hebo", color=black)
        y = draw_centered(fmt(doc.upi_payment.amount_minor), y, base_fs + 2.5, font="hebo")
        try:
            qr_png = _make_qr_png(upi_uri)
            qr_size = 96.0 if paper == "a4" else 78.0
            qx = (width - qr_size) / 2
            y += 4.0
            page.insert_image(pymupdf.Rect(qx, y, qx + qr_size, y + qr_size), stream=qr_png)
            y += qr_size + 4.0
        except Exception:
            pass
        y = draw_centered(doc.upi_payment.upi_id, y, small_fs, color=muted)
        if doc.upi_payment.payee_name:
            y = draw_centered(doc.upi_payment.payee_name, y, small_fs, color=muted)
        y = draw_centered(
            "Scan to pay the restaurant directly, then show staff your confirmation.",
            y,
            max(5.8, small_fs - 0.5),
            color=muted,
        )

    y += 4.0
    y = draw_dashed_rule(y)

    # Footer
    if rest.receipt_footer:
        y = draw_centered(rest.receipt_footer, y, small_fs, font="hebo")
    if rest.receipt_return_message:
        y = draw_centered(rest.receipt_return_message, y, small_fs, color=muted)
    if rest.receipt_terms:
        y = draw_centered(rest.receipt_terms, y, max(5.8, small_fs - 0.5), color=muted)
    if rest.website:
        y = draw_centered(rest.website, y, max(5.8, small_fs - 0.5), color=muted)

    # Optional genuine menu QR code (distinct from the UPI payment QR above)
    if doc.receipt_qr_url:
        try:
            qr_png = _make_qr_png(doc.receipt_qr_url)
            qr_size = 76.0 if paper == "a4" else 60.0
            qx = (width - qr_size) / 2
            y += 6.0
            page.insert_image(pymupdf.Rect(qx, y, qx + qr_size, y + qr_size), stream=qr_png)
            y += qr_size + 4.0
            y = draw_centered("Scan for digital menu", y, max(5.8, small_fs - 0.5), color=muted)
        except Exception:
            pass

    out = pdf.tobytes(deflate=True, garbage=3)
    pdf.close()
    return out


def render_kot_pdf(
    kot: KotDocument,
    *,
    paper: Literal["80mm", "58mm"] = "80mm",
) -> bytes:
    """Render a strictly price-free Kitchen Order Ticket PDF using PyMuPDF."""
    width = _PAPER_WIDTH_PT[paper]
    margin = 10.0
    item_chars = 18 if paper == "58mm" else 26
    est_h = 110.0
    for it in kot.items:
        est_h += 14.0 * max(1, len(_wrap_lines(it.item_name, item_chars)))
        mods = [m for m in [it.variant_label, *it.addon_labels, *it.combo_labels] if m]
        if mods:
            est_h += 10.0 * len(_wrap_lines(" · ".join(mods), item_chars))
        if it.specifications:
            est_h += 10.0 * len(_wrap_lines(f"NOTE: {it.specifications}", item_chars))
        est_h += 6.0
    if kot.customer_notes:
        est_h += 24.0 + 10.0 * len(_wrap_lines(kot.customer_notes, item_chars))
    height = max(180.0, est_h + 24.0)

    pdf = pymupdf.open()
    page = pdf.new_page(width=width, height=height)
    black = (0.0, 0.0, 0.0)
    y = 14.0

    def centered(text: str, fs: float, font: str = "hebo") -> None:
        nonlocal y
        lh = fs * 1.35
        for line in _wrap_lines(text, item_chars + 6):
            tw = pymupdf.get_text_length(line, fontname=font, fontsize=fs)
            tx = max(margin, (width - tw) / 2.0)
            page.insert_text(pymupdf.Point(tx, y + fs), line, fontsize=fs, fontname=font, color=black)
            y += lh

    def rule() -> None:
        nonlocal y
        page.draw_line(pymupdf.Point(margin, y), pymupdf.Point(width - margin, y), color=black, width=0.8, dashes="[2 2] 0")
        y += 7.0

    centered("KITCHEN ORDER TICKET", 10.0 if paper == "58mm" else 11.5, font="hebo")
    centered(kot.restaurant_name, 7.5, font="helv")
    if kot.kot_header:
        centered(kot.kot_header, 7.2, font="helv")
    y += 2.0
    centered(kot.table_number, 13.0 if paper == "58mm" else 15.0, font="hebo")
    centered(f"Order: {kot.order_number} | {kot.display_date} {kot.display_time}", 7.0, font="helv")
    y += 3.0
    rule()

    for it in kot.items:
        lines = _wrap_lines(it.item_name, item_chars)
        for idx, line in enumerate(lines):
            prefix = f"{it.quantity}x " if idx == 0 else "   "
            page.insert_text(pymupdf.Point(margin, y + 9.0), f"{prefix}{line}", fontsize=9.0, fontname="hebo" if idx == 0 else "helv", color=black)
            y += 11.5
        mods = [m for m in [it.variant_label, *it.addon_labels, *it.combo_labels] if m]
        if mods:
            for ml in _wrap_lines(" · ".join(mods), item_chars + 2):
                page.insert_text(pymupdf.Point(margin + 14, y + 7.2), ml, fontsize=7.2, fontname="helv", color=black)
                y += 9.5
        if it.specifications:
            for sl in _wrap_lines(f"NOTE: {it.specifications}", item_chars + 2):
                page.insert_text(pymupdf.Point(margin + 14, y + 7.5), sl, fontsize=7.5, fontname="hebo", color=black)
                y += 10.0
        y += 4.0

    if kot.customer_notes:
        rule()
        for nl in _wrap_lines(f"ORDER NOTE: {kot.customer_notes}", item_chars + 4):
            page.insert_text(pymupdf.Point(margin, y + 7.8), nl, fontsize=7.8, fontname="hebo", color=black)
            y += 10.2

    out = pdf.tobytes(deflate=True, garbage=3)
    pdf.close()
    return out
