"""Tenant-scoped SQLAlchemy 2.0 repositories for Palate Phase 2A."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import uuid

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from backend.app.db.models import (
    AuditLog,
    IngestionJob,
    Menu,
    MenuChangeSetRecord,
    MenuItemIndex,
    MenuRevision,
    Restaurant,
)
from backend.app.schemas.menu import RestaurantMenu


class TenantIsolationError(PermissionError):
    """Raised when a cross-tenant access or mismatched restaurant_id is detected."""


class RestaurantRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def create(
        self,
        *,
        name: str,
        slug: str,
        currency: str = "INR",
        timezone_name: str = "Asia/Kolkata",
    ) -> Restaurant:
        restaurant = Restaurant(
            name=name,
            slug=slug,
            currency=currency,
            timezone=timezone_name,
        )
        self.session.add(restaurant)
        self.session.flush()
        return restaurant

    def get_by_id(self, restaurant_id: uuid.UUID) -> Restaurant | None:
        return self.session.get(Restaurant, restaurant_id)

    def get_by_slug(self, slug: str) -> Restaurant | None:
        stmt = select(Restaurant).where(Restaurant.slug == slug)
        return self.session.scalar(stmt)


class MenuRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def create(self, *, restaurant_id: uuid.UUID, name: str) -> Menu:
        menu = Menu(restaurant_id=restaurant_id, name=name)
        self.session.add(menu)
        self.session.flush()
        return menu

    def get(
        self,
        *,
        restaurant_id: uuid.UUID,
        menu_id: uuid.UUID,
        for_update: bool = False,
    ) -> Menu | None:
        stmt = select(Menu).where(Menu.id == menu_id, Menu.restaurant_id == restaurant_id)
        if for_update:
            stmt = stmt.with_for_update()
        return self.session.scalar(stmt)

    def list_for_restaurant(self, restaurant_id: uuid.UUID) -> list[Menu]:
        stmt = select(Menu).where(Menu.restaurant_id == restaurant_id).order_by(Menu.created_at)
        return list(self.session.scalars(stmt))


class RevisionRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get_by_id(
        self,
        *,
        restaurant_id: uuid.UUID,
        menu_id: uuid.UUID,
        revision_id: uuid.UUID,
    ) -> MenuRevision | None:
        stmt = select(MenuRevision).where(
            MenuRevision.id == revision_id,
            MenuRevision.menu_id == menu_id,
            MenuRevision.restaurant_id == restaurant_id,
        )
        return self.session.scalar(stmt)

    def get_by_number(
        self,
        *,
        restaurant_id: uuid.UUID,
        menu_id: uuid.UUID,
        revision_number: int,
    ) -> MenuRevision | None:
        stmt = select(MenuRevision).where(
            MenuRevision.menu_id == menu_id,
            MenuRevision.restaurant_id == restaurant_id,
            MenuRevision.revision_number == revision_number,
        )
        return self.session.scalar(stmt)

    def list_history(self, *, restaurant_id: uuid.UUID, menu_id: uuid.UUID) -> list[MenuRevision]:
        stmt = (
            select(MenuRevision)
            .where(MenuRevision.restaurant_id == restaurant_id, MenuRevision.menu_id == menu_id)
            .order_by(MenuRevision.revision_number.asc())
        )
        return list(self.session.scalars(stmt))

    def get_latest(self, *, restaurant_id: uuid.UUID, menu_id: uuid.UUID) -> MenuRevision | None:
        stmt = (
            select(MenuRevision)
            .where(MenuRevision.restaurant_id == restaurant_id, MenuRevision.menu_id == menu_id)
            .order_by(MenuRevision.revision_number.desc())
            .limit(1)
        )
        return self.session.scalar(stmt)

    def create_immutable_revision(
        self,
        *,
        restaurant_id: uuid.UUID,
        menu_id: uuid.UUID,
        revision_number: int,
        parent_revision_id: uuid.UUID | None,
        menu_snapshot: RestaurantMenu,
        change_reason: str | None = None,
    ) -> MenuRevision:
        rev = MenuRevision(
            restaurant_id=restaurant_id,
            menu_id=menu_id,
            revision_number=revision_number,
            parent_revision_id=parent_revision_id,
            snapshot=menu_snapshot.model_dump(mode="json"),
            schema_version="1.4",
            content_hash=menu_snapshot.compute_content_hash(),
            review_status=menu_snapshot.review_status.value,
            change_reason=change_reason,
        )
        self.session.add(rev)
        self.session.flush()
        return rev


class MenuItemIndexRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def rebuild_for_revision(
        self,
        *,
        restaurant_id: uuid.UUID,
        menu_id: uuid.UUID,
        revision_id: uuid.UUID,
        menu_snapshot: RestaurantMenu,
    ) -> int:
        """Transactionally project MenuItemIndex rows from the authoritative JSONB snapshot."""
        self.session.execute(
            delete(MenuItemIndex).where(
                MenuItemIndex.restaurant_id == restaurant_id,
                MenuItemIndex.revision_id == revision_id,
            )
        )
        self.session.flush()
        rows: list[MenuItemIndex] = []
        for cat in menu_snapshot.categories:
            for item in cat.items:
                rows.append(
                    MenuItemIndex(
                        restaurant_id=restaurant_id,
                        menu_id=menu_id,
                        revision_id=revision_id,
                        persistent_item_id=item.item_id,
                        item_name=item.original_name,
                        category_name=cat.normalised_name,
                        subcategory_name=None,
                        dietary_type=item.dietary_type.value,
                        availability=item.availability.value,
                        base_price=Decimal(item.base_price) if item.base_price is not None else None,
                        currency=menu_snapshot.currency,
                        is_archived=item.is_archived,
                    )
                )
            for sub in cat.subcategories:
                for item in sub.items:
                    rows.append(
                        MenuItemIndex(
                            restaurant_id=restaurant_id,
                            menu_id=menu_id,
                            revision_id=revision_id,
                            persistent_item_id=item.item_id,
                            item_name=item.original_name,
                            category_name=cat.normalised_name,
                            subcategory_name=sub.normalised_name,
                            dietary_type=item.dietary_type.value,
                            availability=item.availability.value,
                            base_price=Decimal(item.base_price) if item.base_price is not None else None,
                            currency=menu_snapshot.currency,
                            is_archived=item.is_archived,
                        )
                    )
        self.session.add_all(rows)
        self.session.flush()
        return len(rows)

    def list_for_revision(
        self,
        *,
        restaurant_id: uuid.UUID,
        revision_id: uuid.UUID,
        dietary_type: str | None = None,
        include_archived: bool = False,
    ) -> list[MenuItemIndex]:
        stmt = select(MenuItemIndex).where(
            MenuItemIndex.restaurant_id == restaurant_id,
            MenuItemIndex.revision_id == revision_id,
        )
        if dietary_type:
            stmt = stmt.where(MenuItemIndex.dietary_type == dietary_type)
        if not include_archived:
            stmt = stmt.where(MenuItemIndex.is_archived.is_(False))
        return list(self.session.scalars(stmt))


class ChangeSetRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get(
        self,
        *,
        restaurant_id: uuid.UUID,
        menu_id: uuid.UUID,
        change_set_id: uuid.UUID,
        for_update: bool = False,
    ) -> MenuChangeSetRecord | None:
        stmt = select(MenuChangeSetRecord).where(
            MenuChangeSetRecord.id == change_set_id,
            MenuChangeSetRecord.menu_id == menu_id,
            MenuChangeSetRecord.restaurant_id == restaurant_id,
        )
        if for_update:
            stmt = stmt.with_for_update()
        return self.session.scalar(stmt)

    def get_by_idempotency_key(
        self,
        *,
        restaurant_id: uuid.UUID,
        menu_id: uuid.UUID,
        idempotency_key: str,
    ) -> MenuChangeSetRecord | None:
        stmt = select(MenuChangeSetRecord).where(
            MenuChangeSetRecord.restaurant_id == restaurant_id,
            MenuChangeSetRecord.menu_id == menu_id,
            MenuChangeSetRecord.idempotency_key == idempotency_key,
        )
        return self.session.scalar(stmt)

    def create(
        self,
        *,
        restaurant_id: uuid.UUID,
        menu_id: uuid.UUID,
        base_revision_number: int,
        base_content_hash: str,
        mode: str,
        payload: dict,
        idempotency_key: str | None = None,
    ) -> MenuChangeSetRecord:
        rec = MenuChangeSetRecord(
            restaurant_id=restaurant_id,
            menu_id=menu_id,
            base_revision_number=base_revision_number,
            base_content_hash=base_content_hash,
            mode=mode,
            payload=payload,
            idempotency_key=idempotency_key,
        )
        self.session.add(rec)
        self.session.flush()
        return rec


class IngestionJobRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def create(
        self,
        *,
        restaurant_id: uuid.UUID,
        menu_id: uuid.UUID | None,
        mode: str,
        status: str,
        source_filenames: list[str],
        storage_refs: list[str],
        extraction_metrics: dict,
        validation_results: dict,
        warnings: list[str],
        error_message: str | None = None,
    ) -> IngestionJob:
        job = IngestionJob(
            restaurant_id=restaurant_id,
            menu_id=menu_id,
            mode=mode,
            status=status,
            source_filenames=source_filenames,
            storage_refs=storage_refs,
            extraction_metrics=extraction_metrics,
            validation_results=validation_results,
            warnings=warnings,
            error_message=error_message,
            completed_at=datetime.now(timezone.utc) if status in {"completed", "failed"} else None,
        )
        self.session.add(job)
        self.session.flush()
        return job


class AuditLogRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def record(
        self,
        *,
        restaurant_id: uuid.UUID,
        action: str,
        actor: str = "system",
        menu_id: uuid.UUID | None = None,
        revision_id: uuid.UUID | None = None,
        details: dict | None = None,
    ) -> AuditLog:
        entry = AuditLog(
            restaurant_id=restaurant_id,
            menu_id=menu_id,
            revision_id=revision_id,
            action=action,
            actor=actor,
            details=details or {},
        )
        self.session.add(entry)
        self.session.flush()
        return entry

    def list_for_restaurant(self, restaurant_id: uuid.UUID) -> list[AuditLog]:
        stmt = (
            select(AuditLog)
            .where(AuditLog.restaurant_id == restaurant_id)
            .order_by(AuditLog.created_at.asc())
        )
        return list(self.session.scalars(stmt))
