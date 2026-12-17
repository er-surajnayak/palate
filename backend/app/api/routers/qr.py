"""Permanent QR code generation and bulk export (PNG, SVG, ZIP, printable PDF) routes."""

from __future__ import annotations

import re
from typing import Literal
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.api.schemas import QrBulkExportRequest
from backend.app.auth.dependencies import (
    RestaurantAccessContext,
    RestaurantRole,
    get_db_session,
    require_restaurant_role,
)
from backend.app.db.models import Restaurant, RestaurantTable
from backend.app.services.qr_service import (
    QrCardSpec,
    QrContrastError,
    build_qr_destination,
    generate_printable_pdf_cards,
    generate_qr_png,
    generate_qr_svg,
    generate_qr_zip,
)

router = APIRouter(prefix="/restaurants/{restaurant_id}/qr", tags=["qr"])

_HEX_COLOR_PARAM = r"^#[0-9A-Fa-f]{6}$"


def _safe_filename(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-") or "qr"


def _resolve_base_url(request: Request, base_url: str | None) -> str:
    if base_url and base_url.strip():
        return base_url.strip().rstrip("/")
    origin = request.headers.get("origin")
    if origin:
        return origin.rstrip("/")
    return str(request.base_url).rstrip("/")


def _load_logo_bytes(request: Request, restaurant: Restaurant, show_logo: bool) -> bytes | None:
    if not show_logo or not restaurant.logo_storage_key:
        return None
    storage = getattr(request.app.state, "object_storage", None)
    if storage is None:
        return None
    try:
        return storage.download_bytes(restaurant.id, restaurant.logo_storage_key)
    except Exception:
        return None


def _render_single_qr_response(
    *,
    card: QrCardSpec,
    fmt: Literal["png", "svg", "pdf"],
    fg_color: str,
    bg_color: str,
    logo_bytes: bytes | None,
    show_palate_brand: bool,
) -> Response:
    try:
        if fmt == "svg":
            data = generate_qr_svg(card.destination_url, fg_color=fg_color, bg_color=bg_color)
            media_type = "image/svg+xml"
            ext = "svg"
        elif fmt == "pdf":
            data = generate_printable_pdf_cards(
                [card],
                fg_color=fg_color,
                bg_color=bg_color,
                logo_bytes=logo_bytes,
                show_palate_brand=show_palate_brand,
            )
            media_type = "application/pdf"
            ext = "pdf"
        else:
            data = generate_qr_png(
                card.destination_url,
                fg_color=fg_color,
                bg_color=bg_color,
                logo_bytes=logo_bytes,
            )
            media_type = "image/png"
            ext = "png"
    except QrContrastError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    return Response(
        content=data,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{card.filename_stem}.{ext}"',
            "Cache-Control": "private, no-store",
        },
    )


@router.get("/general")
def download_general_qr(
    restaurant_id: uuid.UUID,
    request: Request,
    format: Literal["png", "svg", "pdf"] = Query(default="png"),
    fg_color: str = Query(default="#161616", pattern=_HEX_COLOR_PARAM),
    bg_color: str = Query(default="#FFFFFF", pattern=_HEX_COLOR_PARAM),
    show_logo: bool = Query(default=True),
    show_palate_brand: bool = Query(default=True),
    base_url: str | None = Query(default=None, max_length=512),
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.STAFF)),
    session: Session = Depends(get_db_session),
):
    restaurant = session.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Restaurant not found.")

    resolved_base = _resolve_base_url(request, base_url)
    logo_bytes = _load_logo_bytes(request, restaurant, show_logo)
    card = QrCardSpec(
        filename_stem=f"{_safe_filename(restaurant.slug)}-general-qr",
        restaurant_name=restaurant.name,
        table_label="General Menu",
        section=None,
        destination_url=build_qr_destination(resolved_base, restaurant.slug),
    )
    return _render_single_qr_response(
        card=card,
        fmt=format,
        fg_color=fg_color,
        bg_color=bg_color,
        logo_bytes=logo_bytes,
        show_palate_brand=show_palate_brand,
    )


@router.get("/tables/{table_id}")
def download_table_qr(
    restaurant_id: uuid.UUID,
    table_id: uuid.UUID,
    request: Request,
    format: Literal["png", "svg", "pdf"] = Query(default="png"),
    fg_color: str = Query(default="#161616", pattern=_HEX_COLOR_PARAM),
    bg_color: str = Query(default="#FFFFFF", pattern=_HEX_COLOR_PARAM),
    show_logo: bool = Query(default=True),
    show_palate_brand: bool = Query(default=True),
    base_url: str | None = Query(default=None, max_length=512),
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.STAFF)),
    session: Session = Depends(get_db_session),
):
    restaurant = session.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Restaurant not found.")

    tbl = session.scalar(
        select(RestaurantTable).where(
            RestaurantTable.id == table_id,
            RestaurantTable.restaurant_id == restaurant_id,
        )
    )
    if tbl is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Table not found.")

    resolved_base = _resolve_base_url(request, base_url)
    logo_bytes = _load_logo_bytes(request, restaurant, show_logo)
    card = QrCardSpec(
        filename_stem=f"{_safe_filename(restaurant.slug)}-{_safe_filename(tbl.name)}-{tbl.public_code}",
        restaurant_name=restaurant.name,
        table_label=tbl.name,
        section=tbl.section,
        destination_url=build_qr_destination(resolved_base, restaurant.slug, tbl.public_code),
    )
    return _render_single_qr_response(
        card=card,
        fmt=format,
        fg_color=fg_color,
        bg_color=bg_color,
        logo_bytes=logo_bytes,
        show_palate_brand=show_palate_brand,
    )


def _collect_cards(
    session: Session,
    restaurant: Restaurant,
    body: QrBulkExportRequest,
    resolved_base: str,
) -> list[QrCardSpec]:
    cards: list[QrCardSpec] = []
    if body.include_general:
        cards.append(
            QrCardSpec(
                filename_stem=f"{_safe_filename(restaurant.slug)}-general-qr",
                restaurant_name=restaurant.name,
                table_label="General Menu",
                section=None,
                destination_url=build_qr_destination(resolved_base, restaurant.slug),
            )
        )

    stmt = select(RestaurantTable).where(
        RestaurantTable.restaurant_id == restaurant.id,
        RestaurantTable.is_archived.is_(False),
    )
    if body.table_ids:
        stmt = stmt.where(RestaurantTable.id.in_(body.table_ids))
    else:
        stmt = stmt.where(RestaurantTable.status == "active")
    tables = session.scalars(
        stmt.order_by(RestaurantTable.sort_order.asc(), RestaurantTable.name.asc())
    ).all()

    for tbl in tables:
        cards.append(
            QrCardSpec(
                filename_stem=f"{_safe_filename(restaurant.slug)}-{_safe_filename(tbl.name)}-{tbl.public_code}",
                restaurant_name=restaurant.name,
                table_label=tbl.name,
                section=tbl.section,
                destination_url=build_qr_destination(resolved_base, restaurant.slug, tbl.public_code),
            )
        )
    return cards


@router.post("/export-zip")
def export_qr_zip(
    restaurant_id: uuid.UUID,
    body: QrBulkExportRequest,
    request: Request,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.STAFF)),
    session: Session = Depends(get_db_session),
):
    restaurant = session.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Restaurant not found.")

    resolved_base = _resolve_base_url(request, body.base_url)
    cards = _collect_cards(session, restaurant, body, resolved_base)
    if not cards:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No active tables or general QR selected for export.",
        )

    logo_bytes = _load_logo_bytes(request, restaurant, body.show_logo)
    entries: list[tuple[str, bytes]] = []
    try:
        for card in cards:
            if body.format == "svg":
                data = generate_qr_svg(
                    card.destination_url,
                    fg_color=body.fg_color,
                    bg_color=body.bg_color,
                )
                entries.append((f"{card.filename_stem}.svg", data))
            elif body.format == "pdf":
                data = generate_printable_pdf_cards(
                    [card],
                    fg_color=body.fg_color,
                    bg_color=body.bg_color,
                    logo_bytes=logo_bytes,
                    show_palate_brand=body.show_palate_brand,
                )
                entries.append((f"{card.filename_stem}.pdf", data))
            else:
                data = generate_qr_png(
                    card.destination_url,
                    fg_color=body.fg_color,
                    bg_color=body.bg_color,
                    logo_bytes=logo_bytes,
                )
                entries.append((f"{card.filename_stem}.png", data))
    except QrContrastError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    zip_bytes = generate_qr_zip(entries)
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{_safe_filename(restaurant.slug)}-qr-codes.zip"',
            "Cache-Control": "private, no-store",
        },
    )


@router.post("/printable-pdf")
def export_printable_pdf(
    restaurant_id: uuid.UUID,
    body: QrBulkExportRequest,
    request: Request,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.STAFF)),
    session: Session = Depends(get_db_session),
):
    restaurant = session.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Restaurant not found.")

    resolved_base = _resolve_base_url(request, body.base_url)
    cards = _collect_cards(session, restaurant, body, resolved_base)
    if not cards:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No active tables or general QR selected for PDF export.",
        )

    logo_bytes = _load_logo_bytes(request, restaurant, body.show_logo)
    try:
        pdf_bytes = generate_printable_pdf_cards(
            cards,
            fg_color=body.fg_color,
            bg_color=body.bg_color,
            logo_bytes=logo_bytes,
            show_palate_brand=body.show_palate_brand,
        )
    except QrContrastError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{_safe_filename(restaurant.slug)}-table-cards.pdf"',
            "Cache-Control": "private, no-store",
        },
    )
