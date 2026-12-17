"""Permanent QR code generation, contrast validation, ZIP export, and printable PDF cards."""

from __future__ import annotations

from dataclasses import dataclass
import io
import re
import zipfile

import fitz  # PyMuPDF
from PIL import Image
import segno

HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


class QrContrastError(ValueError):
    """Raised when foreground and background colors lack sufficient QR scan contrast."""


@dataclass(frozen=True)
class QrCardSpec:
    filename_stem: str
    restaurant_name: str
    table_label: str
    section: str | None
    destination_url: str


def _srgb_channel(c: int) -> float:
    s = c / 255.0
    return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4


def _relative_luminance(hex_color: str) -> float:
    if not HEX_COLOR_RE.match(hex_color):
        raise ValueError(f"Invalid hex color '{hex_color}'.")
    r = int(hex_color[1:3], 16)
    g = int(hex_color[3:5], 16)
    b = int(hex_color[5:7], 16)
    return 0.2126 * _srgb_channel(r) + 0.7152 * _srgb_channel(g) + 0.0722 * _srgb_channel(b)


def compute_contrast_ratio(fg_color: str, bg_color: str) -> float:
    l1 = _relative_luminance(fg_color)
    l2 = _relative_luminance(bg_color)
    lighter = max(l1, l2)
    darker = min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def validate_qr_colors(fg_color: str, bg_color: str) -> None:
    ratio = compute_contrast_ratio(fg_color, bg_color)
    if ratio < 3.0:
        raise QrContrastError(
            f"QR foreground ({fg_color}) and background ({bg_color}) contrast ratio ({ratio:.2f}:1) "
            "is too low for reliable scanning. Use at least 3.0:1 contrast."
        )
    if _relative_luminance(fg_color) > _relative_luminance(bg_color):
        raise QrContrastError(
            "QR foreground must be darker than the background for standard camera scanners."
        )


def build_qr_destination(base_url: str, slug: str, public_code: str | None = None) -> str:
    clean_base = base_url.rstrip("/")
    if clean_base.endswith("/m"):
        menu_url = f"{clean_base}/{slug}"
    else:
        menu_url = f"{clean_base}/m/{slug}"
    if public_code:
        return f"{menu_url}?t={public_code}"
    return menu_url


def _overlay_center_logo(qr_png_bytes: bytes, logo_bytes: bytes, bg_color: str) -> bytes:
    """Safely overlay a small centered logo (<= 18% width) on an Error-H QR code."""
    qr_img = Image.open(io.BytesIO(qr_png_bytes)).convert("RGBA")
    logo_img = Image.open(io.BytesIO(logo_bytes)).convert("RGBA")

    qr_w, qr_h = qr_img.size
    box_size = max(24, int(qr_w * 0.18))
    logo_img.thumbnail((box_size, box_size), Image.Resampling.LANCZOS)

    pad = 6
    badge = Image.new("RGBA", (logo_img.width + pad * 2, logo_img.height + pad * 2), bg_color)
    badge.paste(logo_img, (pad, pad), logo_img)

    pos = ((qr_w - badge.width) // 2, (qr_h - badge.height) // 2)
    qr_img.paste(badge, pos, badge)

    out = io.BytesIO()
    qr_img.convert("RGB").save(out, format="PNG")
    return out.getvalue()


def generate_qr_png(
    destination_url: str,
    *,
    fg_color: str = "#161616",
    bg_color: str = "#FFFFFF",
    scale: int = 10,
    border: int = 4,
    logo_bytes: bytes | None = None,
) -> bytes:
    validate_qr_colors(fg_color, bg_color)
    qr = segno.make(destination_url, error="h" if logo_bytes else "m")
    buf = io.BytesIO()
    qr.save(buf, kind="png", scale=scale, border=border, dark=fg_color, light=bg_color)
    png_bytes = buf.getvalue()
    if logo_bytes:
        try:
            png_bytes = _overlay_center_logo(png_bytes, logo_bytes, bg_color)
        except Exception:
            # Fall back to clean QR if logo image cannot be decoded
            pass
    return png_bytes


def generate_qr_svg(
    destination_url: str,
    *,
    fg_color: str = "#161616",
    bg_color: str = "#FFFFFF",
    scale: int = 8,
    border: int = 4,
) -> bytes:
    validate_qr_colors(fg_color, bg_color)
    qr = segno.make(destination_url, error="m")
    buf = io.BytesIO()
    qr.save(buf, kind="svg", scale=scale, border=border, dark=fg_color, light=bg_color, xmldecl=True)
    return buf.getvalue()


def _hex_to_rgb_float(hex_color: str) -> tuple[float, float, float]:
    return (
        int(hex_color[1:3], 16) / 255.0,
        int(hex_color[3:5], 16) / 255.0,
        int(hex_color[5:7], 16) / 255.0,
    )


def generate_printable_pdf_cards(
    cards: list[QrCardSpec],
    *,
    fg_color: str = "#161616",
    bg_color: str = "#FFFFFF",
    logo_bytes: bytes | None = None,
    show_palate_brand: bool = True,
) -> bytes:
    """Render an A4 multi-card print-ready PDF (2x2 cards per page) with quiet zones."""
    validate_qr_colors(fg_color, bg_color)
    doc = fitz.open()
    page_w, page_h = fitz.paper_size("a4")  # 595 x 842 pt
    margin = 28
    gutter = 18
    card_w = (page_w - 2 * margin - gutter) / 2
    card_h = (page_h - 2 * margin - gutter) / 2
    fg_rgb = _hex_to_rgb_float(fg_color)
    bg_rgb = _hex_to_rgb_float(bg_color)

    for idx, card in enumerate(cards):
        if idx % 4 == 0:
            page = doc.new_page(width=page_w, height=page_h)
        slot = idx % 4
        col = slot % 2
        row = slot // 2
        x0 = margin + col * (card_w + gutter)
        y0 = margin + row * (card_h + gutter)
        rect = fitz.Rect(x0, y0, x0 + card_w, y0 + card_h)

        # Card background & subtle cut border
        page.draw_rect(rect, color=(0.82, 0.82, 0.82), fill=bg_rgb, width=0.8)

        # Header accent bar
        header_rect = fitz.Rect(x0, y0, x0 + card_w, y0 + 6)
        page.draw_rect(header_rect, color=fg_rgb, fill=fg_rgb)

        # Restaurant name
        page.insert_textbox(
            fitz.Rect(x0 + 16, y0 + 18, x0 + card_w - 16, y0 + 52),
            card.restaurant_name,
            fontsize=13,
            fontname="helv",
            color=fg_rgb,
            align=fitz.TEXT_ALIGN_CENTER,
        )

        # QR image (centered with generous quiet zone)
        qr_png = generate_qr_png(
            card.destination_url,
            fg_color=fg_color,
            bg_color=bg_color,
            scale=8,
            border=4,
            logo_bytes=logo_bytes,
        )
        qr_size = 175
        qr_x = x0 + (card_w - qr_size) / 2
        qr_y = y0 + 62
        page.insert_image(fitz.Rect(qr_x, qr_y, qr_x + qr_size, qr_y + qr_size), stream=qr_png)

        # Table label & optional section
        label_text = card.table_label if not card.section else f"{card.table_label}  ·  {card.section}"
        page.insert_textbox(
            fitz.Rect(x0 + 14, qr_y + qr_size + 12, x0 + card_w - 14, qr_y + qr_size + 42),
            label_text,
            fontsize=14,
            fontname="helv",
            color=fg_rgb,
            align=fitz.TEXT_ALIGN_CENTER,
        )

        page.insert_textbox(
            fitz.Rect(x0 + 14, qr_y + qr_size + 40, x0 + card_w - 14, qr_y + qr_size + 62),
            "Scan to view live menu",
            fontsize=9.5,
            fontname="helv",
            color=(0.35, 0.35, 0.35),
            align=fitz.TEXT_ALIGN_CENTER,
        )

        if show_palate_brand:
            page.insert_textbox(
                fitz.Rect(x0 + 14, y0 + card_h - 24, x0 + card_w - 14, y0 + card_h - 8),
                "Powered by Palate",
                fontsize=8,
                fontname="helv",
                color=(0.45, 0.45, 0.45),
                align=fitz.TEXT_ALIGN_CENTER,
            )

    pdf_bytes = doc.tobytes(deflate=True)
    doc.close()
    return pdf_bytes


def generate_qr_zip(entries: list[tuple[str, bytes]]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for filename, data in entries:
            zf.writestr(filename, data)
    return buf.getvalue()
