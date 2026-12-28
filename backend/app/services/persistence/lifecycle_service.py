"""Transactional PostgreSQL menu lifecycle service reusing Phase 1.3/1.4 domain logic."""

from __future__ import annotations

from datetime import datetime, timezone
import uuid

from sqlalchemy.orm import Session

from backend.app.db.models import Menu, MenuChangeSetRecord, MenuRevision, Restaurant
from backend.app.repositories import (
    AuditLogRepository,
    ChangeSetRepository,
    MenuItemIndexRepository,
    MenuRepository,
    RestaurantRepository,
    RevisionRepository,
)
from backend.app.schemas.menu import AvailabilityStatus, IdOrigin, MenuReviewStatus, RestaurantMenu
from backend.app.schemas.updates import ChangeAvailabilityOp, ManualUpdateOp, MenuChangeSet
from backend.app.services.ingestion.change_applier import apply_change_set
from backend.app.services.ingestion.manual_updates import apply_manual_operations
from backend.app.services.ingestion.reviewer import mark_menu_reviewed
from backend.app.services.intelligence.embedding_sync import enqueue_embedding_sync_job


class ConcurrencyConflictError(RuntimeError):
    """Raised when optimistic concurrency (revision number or content hash) fails."""


class MenuLifecycleService:
    """Coordinates tenant-scoped menu creation, revisions, change sets, publication, and rollback."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self.restaurants = RestaurantRepository(session)
        self.menus = MenuRepository(session)
        self.revisions = RevisionRepository(session)
        self.item_index = MenuItemIndexRepository(session)
        self.change_sets = ChangeSetRepository(session)
        self.audit = AuditLogRepository(session)

    def create_restaurant(
        self,
        *,
        name: str,
        slug: str,
        currency: str = "INR",
        timezone_name: str = "Asia/Kolkata",
        actor: str = "system",
    ) -> Restaurant:
        restaurant = self.restaurants.create(
            name=name, slug=slug, currency=currency, timezone_name=timezone_name
        )
        self.audit.record(
            restaurant_id=restaurant.id,
            action="restaurant_created",
            actor=actor,
            details={"slug": slug, "currency": currency},
        )
        return restaurant

    def create_menu(
        self,
        *,
        restaurant_id: uuid.UUID,
        name: str,
        actor: str = "system",
    ) -> Menu:
        menu = self.menus.create(restaurant_id=restaurant_id, name=name)
        self.audit.record(
            restaurant_id=restaurant_id,
            menu_id=menu.id,
            action="menu_created",
            actor=actor,
            details={"name": name},
        )
        return menu

    def persist_draft_revision(
        self,
        *,
        restaurant_id: uuid.UUID,
        menu_id: uuid.UUID,
        menu_snapshot: RestaurantMenu,
        change_reason: str = "Initial draft import",
        actor: str = "system",
        expected_revision_number: int | None = None,
    ) -> MenuRevision:
        """Atomically persist an immutable draft revision, rebuild item index, and update draft pointer."""
        menu = self.menus.get(restaurant_id=restaurant_id, menu_id=menu_id, for_update=True)
        if menu is None:
            raise LookupError(f"Menu '{menu_id}' not found for restaurant '{restaurant_id}'.")

        latest = self.revisions.get_latest(restaurant_id=restaurant_id, menu_id=menu_id)
        next_rev_num = (latest.revision_number + 1) if latest else 1

        if expected_revision_number is not None:
            current_num = latest.revision_number if latest else 0
            if current_num != expected_revision_number:
                raise ConcurrencyConflictError(
                    f"Optimistic concurrency conflict: expected revision {expected_revision_number}, found {current_num}."
                )

        # Normalize snapshot revision & mark persisted items with PERSISTENT id_origin
        persisted_snapshot = menu_snapshot.model_copy(deep=True)
        persisted_snapshot.revision = next_rev_num
        for item in persisted_snapshot.all_items():
            item.id_origin = IdOrigin.PERSISTENT

        rev = self.revisions.create_immutable_revision(
            restaurant_id=restaurant_id,
            menu_id=menu_id,
            revision_number=next_rev_num,
            parent_revision_id=latest.id if latest else None,
            menu_snapshot=persisted_snapshot,
            change_reason=change_reason,
        )
        indexed_count = self.item_index.rebuild_for_revision(
            restaurant_id=restaurant_id,
            menu_id=menu_id,
            revision_id=rev.id,
            menu_snapshot=persisted_snapshot,
        )
        menu.current_draft_revision_id = rev.id
        self.session.flush()

        self.audit.record(
            restaurant_id=restaurant_id,
            menu_id=menu_id,
            revision_id=rev.id,
            action="draft_revision_created",
            actor=actor,
            details={
                "revision_number": next_rev_num,
                "indexed_items": indexed_count,
                "reason": change_reason,
            },
        )
        return rev

    def apply_manual_updates(
        self,
        *,
        restaurant_id: uuid.UUID,
        menu_id: uuid.UUID,
        operations: list[ManualUpdateOp],
        expected_revision_number: int,
        actor: str = "system",
        change_reason: str = "Manual update",
    ) -> MenuRevision:
        """Apply typed manual operations to the current draft and persist a new immutable revision."""
        menu = self.menus.get(restaurant_id=restaurant_id, menu_id=menu_id, for_update=True)
        if menu is None or menu.current_draft_revision_id is None:
            raise LookupError("Active draft menu not found.")

        draft_rev = self.revisions.get_by_id(
            restaurant_id=restaurant_id, menu_id=menu_id, revision_id=menu.current_draft_revision_id
        )
        if draft_rev is None:
            raise LookupError("Draft revision not found.")
        if draft_rev.revision_number != expected_revision_number:
            raise ConcurrencyConflictError(
                f"Expected draft revision {expected_revision_number}, found {draft_rev.revision_number}."
            )

        current_menu = RestaurantMenu.model_validate(draft_rev.snapshot)
        updated_menu = apply_manual_operations(current_menu, operations)
        return self.persist_draft_revision(
            restaurant_id=restaurant_id,
            menu_id=menu_id,
            menu_snapshot=updated_menu,
            change_reason=change_reason,
            actor=actor,
            expected_revision_number=draft_rev.revision_number,
        )

    def persist_change_set(
        self,
        *,
        restaurant_id: uuid.UUID,
        menu_id: uuid.UUID,
        change_set: MenuChangeSet,
        idempotency_key: str | None = None,
    ) -> MenuChangeSetRecord:
        menu = self.menus.get(restaurant_id=restaurant_id, menu_id=menu_id)
        if menu is None:
            raise LookupError(f"Menu '{menu_id}' not found for restaurant '{restaurant_id}'.")

        if idempotency_key:
            existing = self.change_sets.get_by_idempotency_key(
                restaurant_id=restaurant_id, menu_id=menu_id, idempotency_key=idempotency_key
            )
            if existing is not None:
                return existing

        return self.change_sets.create(
            restaurant_id=restaurant_id,
            menu_id=menu_id,
            base_revision_number=change_set.base_revision,
            base_content_hash=change_set.base_content_hash,
            mode=change_set.mode.value,
            payload=change_set.model_dump(mode="json"),
            idempotency_key=idempotency_key,
        )

    def apply_persisted_change_set(
        self,
        *,
        restaurant_id: uuid.UUID,
        menu_id: uuid.UUID,
        change_set_record_id: uuid.UUID,
        updated_change_set: MenuChangeSet | None = None,
        actor: str = "system",
    ) -> tuple[MenuRevision, bool]:
        """Transaction-safe, persistently idempotent change-set application.

        Returns (resulting_MenuRevision, already_applied).
        """
        menu = self.menus.get(restaurant_id=restaurant_id, menu_id=menu_id, for_update=True)
        if menu is None or menu.current_draft_revision_id is None:
            raise LookupError("Active draft menu not found.")

        rec = self.change_sets.get(
            restaurant_id=restaurant_id,
            menu_id=menu_id,
            change_set_id=change_set_record_id,
            for_update=True,
        )
        if rec is None:
            raise LookupError(f"Change set '{change_set_record_id}' not found for restaurant '{restaurant_id}'.")

        # Persistent idempotency across process restarts
        if rec.applied and rec.resulting_revision_id is not None:
            existing_rev = self.revisions.get_by_id(
                restaurant_id=restaurant_id, menu_id=menu_id, revision_id=rec.resulting_revision_id
            )
            if existing_rev is not None:
                return existing_rev, True

        draft_rev = self.revisions.get_by_id(
            restaurant_id=restaurant_id, menu_id=menu_id, revision_id=menu.current_draft_revision_id
        )
        if draft_rev is None:
            raise LookupError("Draft revision not found.")

        cs = updated_change_set or MenuChangeSet.model_validate(rec.payload)
        current_menu = RestaurantMenu.model_validate(draft_rev.snapshot)

        if (
            current_menu.revision != cs.base_revision
            or current_menu.compute_content_hash() != cs.base_content_hash
        ):
            raise ConcurrencyConflictError(
                "Stale change set: menu revision or content hash changed since comparison."
            )

        app_result = apply_change_set(current_menu, cs)
        if not app_result.success or app_result.new_menu is None:
            raise ValueError(app_result.error or "Failed to apply change set.")

        new_rev = self.persist_draft_revision(
            restaurant_id=restaurant_id,
            menu_id=menu_id,
            menu_snapshot=app_result.new_menu,
            change_reason=f"Applied change set {cs.change_set_id}",
            actor=actor,
            expected_revision_number=draft_rev.revision_number,
        )

        rec.payload = cs.model_dump(mode="json")
        rec.applied = True
        rec.applied_at = datetime.now(timezone.utc)
        rec.resulting_revision_id = new_rev.id
        self.session.flush()

        self.audit.record(
            restaurant_id=restaurant_id,
            menu_id=menu_id,
            revision_id=new_rev.id,
            action="change_set_applied",
            actor=actor,
            details={"change_set_record_id": str(rec.id), "applied_count": app_result.applied_count},
        )
        return new_rev, False

    def review_and_approve_revision(
        self,
        *,
        restaurant_id: uuid.UUID,
        menu_id: uuid.UUID,
        revision_id: uuid.UUID,
        reviewer: str,
        allow_unresolved_ambiguities: bool = False,
    ) -> MenuRevision:
        """Create a new immutable REVIEWED revision from a draft revision."""
        rev = self.revisions.get_by_id(
            restaurant_id=restaurant_id, menu_id=menu_id, revision_id=revision_id
        )
        if rev is None:
            raise LookupError("Revision not found.")

        snapshot = RestaurantMenu.model_validate(rev.snapshot)
        reviewed_snapshot = mark_menu_reviewed(
            snapshot,
            reviewer=reviewer,
            allow_unresolved_ambiguities=allow_unresolved_ambiguities,
        )
        new_rev = self.persist_draft_revision(
            restaurant_id=restaurant_id,
            menu_id=menu_id,
            menu_snapshot=reviewed_snapshot,
            change_reason=f"Reviewed & approved by {reviewer} (from rev {rev.revision_number})",
            actor=reviewer,
        )
        self.audit.record(
            restaurant_id=restaurant_id,
            menu_id=menu_id,
            revision_id=new_rev.id,
            action="revision_approved",
            actor=reviewer,
            details={"source_revision_number": rev.revision_number},
        )
        return new_rev

    def publish_revision(
        self,
        *,
        restaurant_id: uuid.UUID,
        menu_id: uuid.UUID,
        revision_id: uuid.UUID,
        actor: str = "system",
    ) -> Menu:
        """Atomically publish a reviewed, complete revision without disturbing future drafts."""
        menu = self.menus.get(restaurant_id=restaurant_id, menu_id=menu_id, for_update=True)
        if menu is None:
            raise LookupError("Menu not found.")

        rev = self.revisions.get_by_id(
            restaurant_id=restaurant_id, menu_id=menu_id, revision_id=revision_id
        )
        if rev is None:
            raise LookupError("Revision not found.")
        if rev.review_status != MenuReviewStatus.REVIEWED.value:
            raise ValueError("Only a reviewed/approved revision can be published.")

        snapshot = RestaurantMenu.model_validate(rev.snapshot)
        if not snapshot.extraction_complete:
            raise ValueError("Cannot publish an incomplete extraction revision.")

        active_item_count = sum(1 for item in snapshot.all_items() if not item.is_archived)
        indexed_rows = (
            self.item_index.list_for_revision(restaurant_id=restaurant_id, revision_id=rev.id)
            if hasattr(self.item_index, "list_for_revision")
            else None
        )
        if indexed_rows is None or len([r for r in indexed_rows if not r.is_archived]) != active_item_count:
            self.item_index.rebuild_for_revision(
                restaurant_id=restaurant_id,
                menu_id=menu_id,
                revision_id=rev.id,
                menu_snapshot=snapshot,
            )

        menu.current_published_revision_id = rev.id
        self.session.flush()

        enqueue_embedding_sync_job(
            self.session,
            restaurant_id=restaurant_id,
            menu_id=menu_id,
            revision_id=rev.id,
            revision_number=rev.revision_number,
            menu=snapshot,
        )

        self.audit.record(
            restaurant_id=restaurant_id,
            menu_id=menu_id,
            revision_id=rev.id,
            action="revision_published",
            actor=actor,
            details={
                "revision_number": rev.revision_number,
                "active_item_count": active_item_count,
            },
        )
        return menu

    def get_published_menu(
        self, *, restaurant_id: uuid.UUID, menu_id: uuid.UUID
    ) -> RestaurantMenu | None:
        menu = self.menus.get(restaurant_id=restaurant_id, menu_id=menu_id)
        if menu is None or menu.current_published_revision_id is None:
            return None
        rev = self.revisions.get_by_id(
            restaurant_id=restaurant_id,
            menu_id=menu_id,
            revision_id=menu.current_published_revision_id,
        )
        return RestaurantMenu.model_validate(rev.snapshot) if rev else None

    def get_revision_history(
        self, *, restaurant_id: uuid.UUID, menu_id: uuid.UUID
    ) -> list[MenuRevision]:
        return self.revisions.list_history(restaurant_id=restaurant_id, menu_id=menu_id)

    def rollback_to_revision(
        self,
        *,
        restaurant_id: uuid.UUID,
        menu_id: uuid.UUID,
        target_revision_id: uuid.UUID,
        actor: str = "system",
        publish: bool = True,
    ) -> MenuRevision:
        """Create a new auditable revision from a previous valid snapshot without deleting history."""
        menu = self.menus.get(restaurant_id=restaurant_id, menu_id=menu_id, for_update=True)
        if menu is None:
            raise LookupError("Menu not found.")

        target_rev = self.revisions.get_by_id(
            restaurant_id=restaurant_id, menu_id=menu_id, revision_id=target_revision_id
        )
        if target_rev is None:
            raise LookupError("Target rollback revision not found.")

        restored_snapshot = RestaurantMenu.model_validate(target_rev.snapshot)
        new_rev = self.persist_draft_revision(
            restaurant_id=restaurant_id,
            menu_id=menu_id,
            menu_snapshot=restored_snapshot,
            change_reason=f"Rollback to revision {target_rev.revision_number}",
            actor=actor,
        )
        if publish and new_rev.review_status == MenuReviewStatus.REVIEWED.value:
            menu.current_published_revision_id = new_rev.id
            self.session.flush()
            enqueue_embedding_sync_job(
                self.session,
                restaurant_id=restaurant_id,
                menu_id=menu_id,
                revision_id=new_rev.id,
                revision_number=new_rev.revision_number,
                menu=restored_snapshot,
            )

        self.audit.record(
            restaurant_id=restaurant_id,
            menu_id=menu_id,
            revision_id=new_rev.id,
            action="revision_rollback",
            actor=actor,
            details={
                "target_revision_number": target_rev.revision_number,
                "new_revision_number": new_rev.revision_number,
                "published": publish and new_rev.review_status == MenuReviewStatus.REVIEWED.value,
            },
        )
        return new_rev

    def publish_availability_updates(
        self,
        *,
        restaurant_id: uuid.UUID,
        menu_id: uuid.UUID,
        updates: list[tuple[str, AvailabilityStatus]],
        actor: str = "system",
    ) -> MenuRevision:
        """Scoped transactional availability update directly on the published menu without publishing unrelated draft changes."""
        if not updates:
            raise ValueError("At least one availability update is required.")

        menu = self.menus.get(restaurant_id=restaurant_id, menu_id=menu_id, for_update=True)
        if menu is None or menu.current_published_revision_id is None:
            raise LookupError("No published menu revision found to update availability.")

        pub_rev = self.revisions.get_by_id(
            restaurant_id=restaurant_id,
            menu_id=menu_id,
            revision_id=menu.current_published_revision_id,
        )
        if pub_rev is None:
            raise LookupError("Published revision not found.")

        pub_menu = RestaurantMenu.model_validate(pub_rev.snapshot)
        ops = [
            ChangeAvailabilityOp(item_id=item_id, availability=avail, note="Scoped availability publish")
            for item_id, avail in updates
        ]
        updated_pub = apply_manual_operations(pub_menu, ops)
        updated_pub.review_status = MenuReviewStatus.REVIEWED
        updated_pub.reviewed_by = actor
        updated_pub.reviewed_at = datetime.now(timezone.utc)

        latest = self.revisions.get_latest(restaurant_id=restaurant_id, menu_id=menu_id)
        next_rev_num = (latest.revision_number + 1) if latest else 1
        updated_pub.revision = next_rev_num

        new_pub_rev = self.revisions.create_immutable_revision(
            restaurant_id=restaurant_id,
            menu_id=menu_id,
            revision_number=next_rev_num,
            parent_revision_id=pub_rev.id,
            menu_snapshot=updated_pub,
            change_reason="Scoped availability update & publish",
        )
        self.item_index.rebuild_for_revision(
            restaurant_id=restaurant_id,
            menu_id=menu_id,
            revision_id=new_pub_rev.id,
            menu_snapshot=updated_pub,
        )
        menu.current_published_revision_id = new_pub_rev.id
        enqueue_embedding_sync_job(
            self.session,
            restaurant_id=restaurant_id,
            menu_id=menu_id,
            revision_id=new_pub_rev.id,
            revision_number=new_pub_rev.revision_number,
            menu=updated_pub,
        )

        # If no separate draft exists, keep draft pointer aligned; otherwise sync availability onto the pending draft
        if menu.current_draft_revision_id == pub_rev.id or menu.current_draft_revision_id is None:
            menu.current_draft_revision_id = new_pub_rev.id
        else:
            draft_rev = self.revisions.get_by_id(
                restaurant_id=restaurant_id,
                menu_id=menu_id,
                revision_id=menu.current_draft_revision_id,
            )
            if draft_rev is not None:
                draft_menu = RestaurantMenu.model_validate(draft_rev.snapshot)
                existing_ids = {i.item_id for i in draft_menu.all_items()}
                draft_ops = [op for op in ops if op.item_id in existing_ids]
                if draft_ops:
                    synced_draft = apply_manual_operations(draft_menu, draft_ops)
                    synced_rev_num = new_pub_rev.revision_number + 1
                    synced_draft.revision = synced_rev_num
                    new_draft_rev = self.revisions.create_immutable_revision(
                        restaurant_id=restaurant_id,
                        menu_id=menu_id,
                        revision_number=synced_rev_num,
                        parent_revision_id=draft_rev.id,
                        menu_snapshot=synced_draft,
                        change_reason="Synced live availability update to pending draft",
                    )
                    self.item_index.rebuild_for_revision(
                        restaurant_id=restaurant_id,
                        menu_id=menu_id,
                        revision_id=new_draft_rev.id,
                        menu_snapshot=synced_draft,
                    )
                    menu.current_draft_revision_id = new_draft_rev.id

        self.session.flush()
        self.audit.record(
            restaurant_id=restaurant_id,
            menu_id=menu_id,
            revision_id=new_pub_rev.id,
            action="availability_published",
            actor=actor,
            details={"items_updated": [{"item_id": iid, "availability": av.value} for iid, av in updates]},
        )
        return new_pub_rev
