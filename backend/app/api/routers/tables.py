"""Restaurant table management routes (individual, bulk, sectioning, archival)."""

from __future__ import annotations

from datetime import datetime, timezone
import secrets
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.api.schemas import (
    TableBulkActionRequest,
    TableBulkCreateRequest,
    TableCreateRequest,
    TableResponse,
    TableUpdateRequest,
)
from backend.app.auth.dependencies import (
    RestaurantAccessContext,
    RestaurantRole,
    get_db_session,
    require_restaurant_role,
)
from backend.app.db.models import RestaurantTable
from backend.app.services.subscriptions import (
    EntitlementContext,
    assert_quota_available,
    require_entitlement,
)

router = APIRouter(prefix="/restaurants/{restaurant_id}/tables", tags=["tables"])


def _generate_public_code() -> str:
    return f"tbl_{secrets.token_hex(5)}"


def _to_table_response(tbl: RestaurantTable) -> TableResponse:
    return TableResponse(
        id=tbl.id,
        restaurant_id=tbl.restaurant_id,
        public_code=tbl.public_code,
        name=tbl.name,
        section=tbl.section,
        capacity=tbl.capacity,
        status=tbl.status,
        is_archived=tbl.is_archived,
        archived_at=tbl.archived_at,
        sort_order=tbl.sort_order,
        created_at=tbl.created_at,
        updated_at=tbl.updated_at,
    )


def _normalize_section(section: str | None) -> str | None:
    if section is None:
        return None
    cleaned = section.strip()
    return cleaned or None


def _get_restaurant_table(
    session: Session,
    restaurant_id: uuid.UUID,
    table_id: uuid.UUID,
) -> RestaurantTable:
    tbl = session.scalar(
        select(RestaurantTable).where(
            RestaurantTable.id == table_id,
            RestaurantTable.restaurant_id == restaurant_id,
        )
    )
    if tbl is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Table not found.")
    return tbl


@router.get("", response_model=list[TableResponse])
def list_tables(
    restaurant_id: uuid.UUID,
    search: str | None = Query(default=None, max_length=120),
    section: str | None = Query(default=None, max_length=80),
    status_filter: str | None = Query(default=None, alias="status"),
    include_archived: bool = Query(default=False),
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.STAFF)),
    session: Session = Depends(get_db_session),
):
    stmt = select(RestaurantTable).where(RestaurantTable.restaurant_id == restaurant_id)
    if not include_archived:
        stmt = stmt.where(RestaurantTable.is_archived.is_(False))
    if section is not None:
        norm_sec = _normalize_section(section)
        if norm_sec:
            stmt = stmt.where(func.lower(RestaurantTable.section) == norm_sec.lower())
    if status_filter in {"active", "inactive"}:
        stmt = stmt.where(RestaurantTable.status == status_filter)
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            RestaurantTable.name.ilike(pattern) | RestaurantTable.section.ilike(pattern)
        )

    rows = session.scalars(
        stmt.order_by(RestaurantTable.sort_order.asc(), RestaurantTable.name.asc())
    ).all()
    return [_to_table_response(t) for t in rows]


@router.post("", response_model=TableResponse, status_code=status.HTTP_201_CREATED)
def create_table(
    restaurant_id: uuid.UUID,
    body: TableCreateRequest,
    ent: EntitlementContext = Depends(require_entitlement(None, minimum_role=RestaurantRole.MANAGER, require_writes=True)),
    session: Session = Depends(get_db_session),
):
    current_tables = int(
        session.scalar(
            select(func.count(RestaurantTable.id)).where(
                RestaurantTable.restaurant_id == restaurant_id,
                RestaurantTable.is_archived.is_(False),
            )
        )
        or 0
    )
    assert_quota_available(ent.resolved, "max_tables_per_restaurant", current_tables, increment=1)
    clean_name = body.name.strip()
    clean_section = _normalize_section(body.section)
    max_order = session.scalar(
        select(func.coalesce(func.max(RestaurantTable.sort_order), 0)).where(
            RestaurantTable.restaurant_id == restaurant_id
        )
    )
    tbl = RestaurantTable(
        restaurant_id=restaurant_id,
        public_code=_generate_public_code(),
        name=clean_name,
        section=clean_section,
        capacity=body.capacity,
        status=body.status,
        sort_order=int(max_order or 0) + 1,
    )
    session.add(tbl)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A table named '{clean_name}' already exists in this section.",
        ) from exc
    return _to_table_response(tbl)


@router.post("/bulk", response_model=list[TableResponse], status_code=status.HTTP_201_CREATED)
def bulk_create_tables(
    restaurant_id: uuid.UUID,
    body: TableBulkCreateRequest,
    ent: EntitlementContext = Depends(require_entitlement(None, minimum_role=RestaurantRole.MANAGER, require_writes=True)),
    session: Session = Depends(get_db_session),
):
    current_tables = int(
        session.scalar(
            select(func.count(RestaurantTable.id)).where(
                RestaurantTable.restaurant_id == restaurant_id,
                RestaurantTable.is_archived.is_(False),
            )
        )
        or 0
    )
    assert_quota_available(
        ent.resolved, "max_tables_per_restaurant", current_tables, increment=body.count
    )
    clean_prefix = body.prefix.strip()
    clean_section = _normalize_section(body.section)
    end_num = body.starting_number + body.count - 1
    pad_width = max(2, len(str(end_num)))

    max_order = int(
        session.scalar(
            select(func.coalesce(func.max(RestaurantTable.sort_order), 0)).where(
                RestaurantTable.restaurant_id == restaurant_id
            )
        )
        or 0
    )

    created: list[RestaurantTable] = []
    for offset in range(body.count):
        num = body.starting_number + offset
        name = f"{clean_prefix} {num:0{pad_width}d}"
        tbl = RestaurantTable(
            restaurant_id=restaurant_id,
            public_code=_generate_public_code(),
            name=name,
            section=clean_section,
            capacity=body.capacity,
            status="active",
            sort_order=max_order + offset + 1,
        )
        session.add(tbl)
        created.append(tbl)

    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="One or more table names in this bulk range already exist in the selected section.",
        ) from exc

    return [_to_table_response(t) for t in created]


@router.patch("/{table_id}", response_model=TableResponse)
def update_table(
    restaurant_id: uuid.UUID,
    table_id: uuid.UUID,
    body: TableUpdateRequest,
    ent: EntitlementContext = Depends(require_entitlement(None, minimum_role=RestaurantRole.MANAGER, require_writes=True)),
    session: Session = Depends(get_db_session),
):
    tbl = _get_restaurant_table(session, restaurant_id, table_id)
    if tbl.is_archived:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Archived tables cannot be edited. Restore the table first.",
        )

    updates = body.model_dump(exclude_unset=True)
    if "name" in updates and updates["name"] is not None:
        tbl.name = updates["name"].strip()
    if "section" in updates:
        tbl.section = _normalize_section(updates["section"])
    if "capacity" in updates:
        tbl.capacity = updates["capacity"]
    if "status" in updates and updates["status"] is not None:
        tbl.status = updates["status"]

    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A table named '{tbl.name}' already exists in this section.",
        ) from exc
    return _to_table_response(tbl)


@router.post("/{table_id}/archive", response_model=TableResponse)
def archive_table(
    restaurant_id: uuid.UUID,
    table_id: uuid.UUID,
    ent: EntitlementContext = Depends(require_entitlement(None, minimum_role=RestaurantRole.MANAGER, require_writes=True)),
    session: Session = Depends(get_db_session),
):
    tbl = _get_restaurant_table(session, restaurant_id, table_id)
    if not tbl.is_archived:
        tbl.is_archived = True
        tbl.status = "inactive"
        tbl.archived_at = datetime.now(timezone.utc)
        session.flush()
    return _to_table_response(tbl)


@router.post("/{table_id}/restore", response_model=TableResponse)
def restore_table(
    restaurant_id: uuid.UUID,
    table_id: uuid.UUID,
    ent: EntitlementContext = Depends(require_entitlement(None, minimum_role=RestaurantRole.MANAGER, require_writes=True)),
    session: Session = Depends(get_db_session),
):
    tbl = _get_restaurant_table(session, restaurant_id, table_id)
    if tbl.is_archived:
        current_tables = int(
            session.scalar(
                select(func.count(RestaurantTable.id)).where(
                    RestaurantTable.restaurant_id == restaurant_id,
                    RestaurantTable.is_archived.is_(False),
                )
            )
            or 0
        )
        assert_quota_available(ent.resolved, "max_tables_per_restaurant", current_tables, increment=1)
        tbl.is_archived = False
        tbl.archived_at = None
        tbl.status = "active"
        try:
            session.flush()
        except IntegrityError as exc:
            session.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot restore '{tbl.name}' because an active table with that name already exists in this section.",
            ) from exc
    return _to_table_response(tbl)


@router.post("/bulk-action", response_model=list[TableResponse])
def bulk_action_tables(
    restaurant_id: uuid.UUID,
    body: TableBulkActionRequest,
    ent: EntitlementContext = Depends(require_entitlement(None, minimum_role=RestaurantRole.MANAGER, require_writes=True)),
    session: Session = Depends(get_db_session),
):
    tables = session.scalars(
        select(RestaurantTable).where(
            RestaurantTable.restaurant_id == restaurant_id,
            RestaurantTable.id.in_(body.table_ids),
        )
    ).all()
    if not tables:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No matching tables found.")

    now = datetime.now(timezone.utc)
    clean_section = _normalize_section(body.section)
    for tbl in tables:
        if body.action == "activate":
            if not tbl.is_archived:
                tbl.status = "active"
        elif body.action == "deactivate":
            tbl.status = "inactive"
        elif body.action == "archive":
            tbl.is_archived = True
            tbl.status = "inactive"
            tbl.archived_at = now
        elif body.action == "set_section":
            if not tbl.is_archived:
                tbl.section = clean_section

    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Bulk action caused a duplicate table name conflict in the target section.",
        ) from exc
    return [_to_table_response(t) for t in tables]
