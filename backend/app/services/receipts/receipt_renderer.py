"""Deterministic print-optimized HTML/CSS renderers for POS receipts and price-free KOT tickets."""

from __future__ import annotations

from html import escape
from typing import Literal

from backend.app.services.receipts.receipt_schema import KotDocument, ReceiptDocument
from backend.app.services.receipts.receipt_service import format_minor_decimal


def _paper_css_width(paper: Literal["a4", "80mm", "58mm"]) -> str:
    if paper == "58mm":
        return "58mm"
    if paper == "a4":
        return "180mm"
    return "80mm"


def render_receipt_html(
    doc: ReceiptDocument,
    *,
    paper: Literal["a4", "80mm", "58mm"] = "80mm",
) -> str:
    """Render a standalone, print-ready POS receipt HTML document."""
    width = _paper_css_width(paper)
    font_size = "11px" if paper == "58mm" else "12px"
    rest = doc.restaurant
    location_parts = [p for p in [rest.address, rest.city, rest.state, rest.pin_code] if p]
    location_line = ", ".join(location_parts)

    rows_html = []
    for it in doc.items:
        mods = [m for m in [it.variant_label, *it.addon_labels, *it.combo_labels] if m]
        mod_html = f'<div class="meta-sub">{escape(" · ".join(mods))}</div>' if mods else ""
        spec_html = f'<div class="meta-sub">Note: {escape(it.specifications)}</div>' if it.specifications else ""
        rows_html.append(
            f'<tr>'
            f'<td class="col-item"><div class="item-name">{escape(it.item_name)}</div>{mod_html}{spec_html}</td>'
            f'<td class="col-qty">{it.quantity}</td>'
            f'<td class="col-amt">{escape(format_minor_decimal(it.line_total_minor, doc.currency))}</td>'
            f'</tr>'
        )

    tax_html = "".join(
        f'<div class="sum-row"><span>{escape(t.name)} ({t.bps / 100:.2f}%'
        f'{" incl." if doc.tax_inclusive else ""})</span>'
        f'<span>{escape(format_minor_decimal(t.amount_minor, doc.currency))}</span></div>'
        for t in doc.tax_breakdown
    )

    discount_html = ""
    if doc.discount_minor > 0:
        reason = f" ({escape(doc.discount_reason)})" if doc.discount_reason else ""
        discount_html = (
            f'<div class="sum-row"><span>Discount{reason}</span>'
            f'<span>-{escape(format_minor_decimal(doc.discount_minor, doc.currency))}</span></div>'
        )

    service_html = ""
    if doc.service_charge_minor > 0:
        service_html = (
            f'<div class="sum-row"><span>Service Charge</span>'
            f'<span>{escape(format_minor_decimal(doc.service_charge_minor, doc.currency))}</span></div>'
        )

    round_html = ""
    if doc.round_off_minor != 0:
        prefix = "+" if doc.round_off_minor > 0 else ""
        round_html = (
            f'<div class="sum-row"><span>Round-off</span>'
            f'<span>{prefix}{escape(format_minor_decimal(doc.round_off_minor, doc.currency))}</span></div>'
        )

    payment_section = ""
    if doc.has_payment_records:
        p_rows = "".join(
            f'<div class="sum-row"><span>{escape(p.method_label)}'
            f'{" · " + escape(p.reference_code) if p.reference_code else ""}</span>'
            f'<span>{escape(format_minor_decimal(p.amount_minor, doc.currency))}</span></div>'
            for p in doc.payments
        )
        payment_section = (
            '<div class="rule"></div>'
            '<div class="section-label">PAYMENT RECORDS</div>'
            f'{p_rows}'
            f'<div class="sum-row bold"><span>Amount Paid</span>'
            f'<span>{escape(format_minor_decimal(doc.paid_minor, doc.currency))}</span></div>'
            f'<div class="sum-row"><span>Balance Due</span>'
            f'<span>{escape(format_minor_decimal(doc.outstanding_minor, doc.currency))}</span></div>'
        )
    else:
        payment_section = (
            '<div class="rule"></div>'
            f'<div class="status-line">Status: {escape(doc.bill_status_label)}</div>'
        )

    split_html = ""
    if doc.split_shares:
        s_rows = "".join(
            f'<div class="sum-row"><span>{escape(s.label)}</span>'
            f'<span>{escape(format_minor_decimal(s.amount_minor, doc.currency))}</span></div>'
            for s in doc.split_shares
        )
        split_html = f'<div class="rule"></div><div class="section-label">SPLIT SUMMARY ({escape(doc.split_mode or "split").upper()})</div>{s_rows}'

    footer_bits = []
    if rest.receipt_footer:
        footer_bits.append(f'<p class="footer-strong">{escape(rest.receipt_footer)}</p>')
    if rest.receipt_return_message:
        footer_bits.append(f'<p>{escape(rest.receipt_return_message)}</p>')
    if rest.receipt_terms:
        footer_bits.append(f'<p class="footer-muted">{escape(rest.receipt_terms)}</p>')
    if rest.website:
        footer_bits.append(f'<p class="footer-muted">{escape(rest.website)}</p>')

    page_size = "A4" if paper == "a4" else f"{paper} auto"
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>Receipt {escape(doc.bill_number)}</title>
<style>
  @page {{ size: {page_size}; margin: {"12mm" if paper == "a4" else "3mm"}; }}
  body {{ margin: 0; padding: 0; background: #fff; color: #111; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: {font_size}; line-height: 1.35; }}
  .receipt {{ width: {width}; max-width: 100%; margin: 0 auto; padding: {"16px" if paper == "a4" else "6px"}; box-sizing: border-box; }}
  .center {{ text-align: center; }}
  .brand {{ font-size: {"18px" if paper == "a4" else "14px"}; font-weight: 800; letter-spacing: 0.04em; text-transform: uppercase; margin: 0; }}
  .sub {{ margin: 2px 0; font-size: 10px; color: #333; }}
  .rule {{ border-top: 1px dashed #444; margin: 8px 0; }}
  .meta-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 2px 8px; font-size: 10px; }}
  .meta-right {{ text-align: right; }}
  table {{ width: 100%; border-collapse: collapse; }}
  th {{ font-size: 10px; text-transform: uppercase; border-bottom: 1px dashed #444; padding-bottom: 4px; text-align: left; }}
  th.col-qty, td.col-qty {{ text-align: center; width: 32px; vertical-align: top; }}
  th.col-amt, td.col-amt {{ text-align: right; white-space: nowrap; vertical-align: top; font-variant-numeric: tabular-nums; }}
  td {{ padding: 4px 0; vertical-align: top; word-break: break-word; }}
  .item-name {{ font-weight: 600; }}
  .meta-sub {{ font-size: 10px; color: #444; }}
  .sum-row {{ display: flex; justify-content: space-between; gap: 8px; padding: 1px 0; font-variant-numeric: tabular-nums; }}
  .sum-row.bold {{ font-weight: 700; }}
  .grand {{ display: flex; justify-content: space-between; font-weight: 800; font-size: 14px; border-top: 1px solid #111; border-bottom: 1px solid #111; padding: 5px 0; margin-top: 4px; font-variant-numeric: tabular-nums; }}
  .section-label {{ font-size: 10px; font-weight: 700; letter-spacing: 0.05em; margin-bottom: 3px; }}
  .status-line {{ text-align: center; font-weight: 700; font-size: 10px; text-transform: uppercase; }}
  .footer p {{ margin: 3px 0; text-align: center; font-size: 10px; }}
  .footer-strong {{ font-weight: 700; }}
  .footer-muted {{ color: #555; font-size: 9px; }}
</style>
</head>
<body>
  <main class="receipt" data-paper="{paper}">
    <div class="center">
      <p class="brand">{escape(rest.legal_name)}</p>
      {f'<p class="sub">{escape(rest.tagline)}</p>' if rest.tagline else ''}
      {f'<p class="sub">{escape(location_line)}</p>' if location_line else ''}
      {f'<p class="sub">Tel: {escape(rest.phone)}</p>' if rest.phone else ''}
      {f'<p class="sub"><strong>GSTIN: {escape(rest.gstin)}</strong></p>' if rest.gstin else ''}
      {f'<p class="sub">{escape(rest.receipt_header)}</p>' if rest.receipt_header else ''}
    </div>
    <div class="rule"></div>
    <div class="meta-grid">
      <div><strong>Bill:</strong> {escape(doc.bill_number)}</div>
      <div class="meta-right"><strong>Order:</strong> {escape(doc.order_number)}</div>
      <div><strong>Date:</strong> {escape(doc.display_date)}</div>
      <div class="meta-right"><strong>Time:</strong> {escape(doc.display_time)}</div>
      <div><strong>Table:</strong> {escape(doc.table_number)}</div>
      <div class="meta-right">{f'<strong>Guest:</strong> {escape(doc.customer_name)}' if doc.customer_name else ''}</div>
    </div>
    <div class="rule"></div>
    <table>
      <thead><tr><th class="col-item">Item</th><th class="col-qty">Qty</th><th class="col-amt">Amount</th></tr></thead>
      <tbody>{"".join(rows_html)}</tbody>
    </table>
    <div class="rule"></div>
    <div class="sum-row"><span>Subtotal</span><span>{escape(format_minor_decimal(doc.subtotal_minor, doc.currency))}</span></div>
    {discount_html}
    {service_html}
    {tax_html}
    {round_html}
    <div class="grand"><span>TOTAL</span><span>{escape(format_minor_decimal(doc.grand_total_minor, doc.currency))}</span></div>
    {payment_section}
    {split_html}
    <div class="rule"></div>
    <div class="footer">{"".join(footer_bits)}</div>
  </main>
</body>
</html>"""


def render_kot_html(
    kot: KotDocument,
    *,
    paper: Literal["80mm", "58mm"] = "80mm",
) -> str:
    """Render a strictly price-free thermal Kitchen Order Ticket HTML document."""
    width = _paper_css_width(paper)
    rows = []
    for it in kot.items:
        mods = [m for m in [it.variant_label, *it.addon_labels, *it.combo_labels] if m]
        mod_html = f'<div class="sub">{escape(" · ".join(mods))}</div>' if mods else ""
        spec_html = f'<div class="note">NOTE: {escape(it.specifications)}</div>' if it.specifications else ""
        rows.append(
            f'<div class="kot-item">'
            f'<div class="kot-line"><span class="qty">{it.quantity}×</span><span class="name">{escape(it.item_name)}</span></div>'
            f'{mod_html}{spec_html}'
            f'</div>'
        )
    notes_html = f'<div class="rule"></div><div class="note">ORDER NOTE: {escape(kot.customer_notes)}</div>' if kot.customer_notes else ""
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>KOT {escape(kot.order_number)}</title>
<style>
  @page {{ size: {paper} auto; margin: 3mm; }}
  body {{ margin: 0; background: #fff; color: #000; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 12px; }}
  .kot {{ width: {width}; max-width: 100%; margin: 0 auto; padding: 6px; box-sizing: border-box; }}
  .center {{ text-align: center; }}
  .title {{ font-size: 15px; font-weight: 800; letter-spacing: 0.08em; margin: 0; }}
  .table {{ font-size: 18px; font-weight: 900; margin: 4px 0; }}
  .rule {{ border-top: 1px dashed #000; margin: 7px 0; }}
  .kot-item {{ padding: 4px 0; border-bottom: 1px dotted #aaa; }}
  .kot-line {{ display: flex; gap: 8px; font-size: 13px; font-weight: 700; }}
  .qty {{ min-width: 28px; }}
  .sub {{ font-size: 10px; margin-left: 36px; }}
  .note {{ font-size: 11px; font-weight: 700; margin-left: 36px; margin-top: 2px; }}
</style>
</head>
<body>
  <main class="kot" data-paper="{paper}">
    <div class="center">
      <p class="title">KITCHEN ORDER TICKET</p>
      <p class="sub">{escape(kot.restaurant_name)}</p>
      {f'<p class="sub">{escape(kot.kot_header)}</p>' if kot.kot_header else ''}
      <p class="table">{escape(kot.table_number)}</p>
      <p class="sub">Order: {escape(kot.order_number)} · {escape(kot.display_date)} {escape(kot.display_time)}</p>
    </div>
    <div class="rule"></div>
    {"".join(rows)}
    {notes_html}
  </main>
</body>
</html>"""
