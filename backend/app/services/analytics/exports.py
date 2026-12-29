"""Deterministic CSV, XLSX (openpyxl), and PDF (PyMuPDF) report exports with formula-injection protection."""

from __future__ import annotations

import csv
import io
from typing import Any, Literal

import openpyxl
import pymupdf
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.db.models import Bill, Restaurant
from backend.app.services.analytics.dishes_service import get_dish_analytics
from backend.app.services.analytics.revenue_service import get_revenue_analytics
from backend.app.services.analytics.tables_service import get_table_analytics
from backend.app.services.analytics.timezone_utils import DateWindow
from backend.app.services.receipts.receipt_service import format_minor_decimal

ExportCategory = Literal["revenue", "items", "tables", "bills"]
ExportFormat = Literal["csv", "xlsx", "pdf"]


def sanitize_csv_cell(value: Any) -> Any:
    """Neutralize spreadsheet formula injection in CSV/XLSX text cells."""
    if isinstance(value, str) and value and (
        value[0] in {"=", "+", "-", "@", "\t", "\r", "\n"}
        or value.lstrip()[:1] in {"=", "+", "-", "@"}
    ):
        return "'" + value
    return value


def _build_export_table(
    session: Session,
    *,
    restaurant: Restaurant,
    category: ExportCategory,
    window: DateWindow,
) -> tuple[str, list[str], list[list[Any]]]:
    cur = restaurant.currency or "INR"
    if category == "revenue":
        data = get_revenue_analytics(session, restaurant_id=restaurant.id, currency=cur, window=window)
        headers = ["Date", "Orders", f"Order Value ({cur})", "Billed Count", f"Billed Revenue ({cur})"]
        rows = [
            [
                d["date"],
                d["orders_count"],
                format_minor_decimal(d["order_value_minor"], cur, ascii_symbol=True),
                d["billed_count"],
                format_minor_decimal(d["billed_revenue_minor"], cur, ascii_symbol=True),
            ]
            for d in data["daily_series"]
        ]
        return "Revenue Report", headers, rows

    if category == "items":
        data = get_dish_analytics(session, restaurant_id=restaurant.id, currency=cur, window=window, limit=200, offset=0)
        headers = ["Item", "Category", "Qty Sold", "Rejected Qty", f"Revenue ({cur})", "Share %"]
        rows = [
            [
                it["item_name"],
                it["category"],
                it["quantity_sold"],
                it["rejected_quantity"],
                format_minor_decimal(it["revenue_minor"], cur, ascii_symbol=True),
                f"{it['revenue_share_bps'] / 100:.2f}%",
            ]
            for it in data["items"]
        ]
        return "Dish Performance Report", headers, rows

    if category == "tables":
        data = get_table_analytics(session, restaurant_id=restaurant.id, currency=cur, window=window)
        headers = ["Table", "Section", "Orders", f"Billed Revenue ({cur})", f"Avg Bill ({cur})", "QR Visits", "Avg Duration (m)"]
        rows = [
            [
                t["table_name"],
                t["section"] or "",
                t["orders_count"],
                format_minor_decimal(t["billed_revenue_minor"], cur, ascii_symbol=True),
                format_minor_decimal(t["average_bill_minor"], cur, ascii_symbol=True),
                t["qr_visits"],
                t["avg_dining_duration_minutes"] if t["avg_dining_duration_minutes"] is not None else "",
            ]
            for t in data["tables"]
        ]
        return "Table Performance Report", headers, rows

    bills = list(
        session.scalars(
            select(Bill)
            .where(
                Bill.restaurant_id == restaurant.id,
                Bill.created_at >= window.start_utc,
                Bill.created_at <= window.end_utc,
            )
            .order_by(Bill.created_at.desc())
            .limit(500)
        ).all()
    )
    headers = ["Bill #", "Order #", "Table", "Status", f"Subtotal ({cur})", f"Discount ({cur})", f"Tax ({cur})", f"Grand Total ({cur})"]
    rows = [
        [
            b.bill_number,
            (b.receipt_snapshot or {}).get("order_number", ""),
            (b.receipt_snapshot or {}).get("table_number", ""),
            b.status,
            format_minor_decimal(b.subtotal_minor, b.currency, ascii_symbol=True),
            format_minor_decimal(b.discount_minor, b.currency, ascii_symbol=True),
            format_minor_decimal(b.tax_total_minor, b.currency, ascii_symbol=True),
            format_minor_decimal(b.grand_total_minor, b.currency, ascii_symbol=True),
        ]
        for b in bills
    ]
    return "Bills Report", headers, rows


def _render_csv(headers: list[str], rows: list[list[Any]]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([sanitize_csv_cell(h) for h in headers])
    for row in rows:
        writer.writerow([sanitize_csv_cell(cell) for cell in row])
    return buf.getvalue().encode("utf-8-sig")


def _render_xlsx(title: str, restaurant_name: str, date_range: str, headers: list[str], rows: list[list[Any]]) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = title[:31]
    ws.append([sanitize_csv_cell(f"{restaurant_name} — {title}")])
    ws.append([sanitize_csv_cell(f"Period: {date_range}")])
    ws.append([])
    ws.append([sanitize_csv_cell(h) for h in headers])
    for row in rows:
        ws.append([sanitize_csv_cell(c) for c in row])
    for col_idx, header in enumerate(headers, start=1):
        max_len = max([len(str(header))] + [len(str(r[col_idx - 1])) for r in rows[:100]])
        ws.column_dimensions[openpyxl.utils.get_column_letter(col_idx)].width = min(40, max(12, max_len + 3))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _render_pdf(title: str, restaurant_name: str, date_range: str, headers: list[str], rows: list[list[Any]]) -> bytes:
    pdf = pymupdf.open()
    page_w, page_h = 842.0, 595.0  # A4 landscape for clean multi-column reports
    margin = 36.0
    col_w = (page_w - 2 * margin) / max(1, len(headers))

    def new_page():
        pg = pdf.new_page(width=page_w, height=page_h)
        pg.insert_text(pymupdf.Point(margin, 36), f"{restaurant_name} — {title}", fontsize=14, fontname="hebo")
        pg.insert_text(pymupdf.Point(margin, 52), f"Period: {date_range}  |  Rows: {len(rows)}", fontsize=9, fontname="helv", color=(0.35, 0.33, 0.31))
        y = 72.0
        for idx, h in enumerate(headers):
            pg.insert_text(pymupdf.Point(margin + idx * col_w, y), str(h)[:22], fontsize=8.5, fontname="hebo")
        pg.draw_line(pymupdf.Point(margin, y + 5), pymupdf.Point(page_w - margin, y + 5), width=0.8)
        return pg, y + 18.0

    page, y = new_page()
    for row in rows:
        if y > page_h - 40:
            page, y = new_page()
        for idx, val in enumerate(row):
            page.insert_text(pymupdf.Point(margin + idx * col_w, y), str(val)[:26], fontsize=8.0, fontname="helv")
        y += 14.0

    if not rows:
        page.insert_text(pymupdf.Point(margin, y + 10), "No data recorded for this period.", fontsize=9.5, fontname="helv", color=(0.4, 0.4, 0.4))

    out = pdf.tobytes(deflate=True, garbage=3)
    pdf.close()
    return out


def generate_analytics_export(
    session: Session,
    *,
    restaurant: Restaurant,
    category: ExportCategory,
    fmt: ExportFormat,
    window: DateWindow,
) -> tuple[bytes, str, str, int]:
    """Return (file_bytes, media_type, filename, row_count)."""
    title, headers, rows = _build_export_table(
        session, restaurant=restaurant, category=category, window=window
    )
    date_range = f"{window.start_date.isoformat()} to {window.end_date.isoformat()} ({window.tz_name})"
    filename = f"{restaurant.slug}-{category}-{window.start_date.isoformat()}-to-{window.end_date.isoformat()}.{fmt}"

    if fmt == "csv":
        return _render_csv(headers, rows), "text/csv; charset=utf-8", filename, len(rows)
    if fmt == "xlsx":
        return (
            _render_xlsx(title, restaurant.name, date_range, headers, rows),
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            filename,
            len(rows),
        )
    return _render_pdf(title, restaurant.name, date_range, headers, rows), "application/pdf", filename, len(rows)
