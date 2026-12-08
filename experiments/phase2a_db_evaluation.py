"""Phase 2A real-world database evaluation using the 273-item Cafe Stories dataset.

Requires DATABASE_URL configured in .env or the environment. Preserves the original
datasets/processed/cafe-stories/menu.json untouched.
"""

from __future__ import annotations

from decimal import Decimal
import json
from pathlib import Path
import uuid

from alembic import command
from alembic.config import Config

from backend.app.core.config import get_settings
from backend.app.db.session import create_db_engine, create_session_factory, session_scope
from backend.app.schemas.menu import RestaurantMenu
from backend.app.schemas.updates import IngestionMode, UpdatePriceOp
from backend.app.services.ingestion.change_applier import approve_all_valid
from backend.app.services.ingestion.comparator import compare_menus
from backend.app.services.persistence import ConcurrencyConflictError, MenuLifecycleService


def run_db_evaluation() -> dict:
    settings = get_settings()
    if not settings.database_url:
        raise RuntimeError("DATABASE_URL is not configured. Cannot run Phase 2A PostgreSQL evaluation.")

    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", settings.database_url)
    command.upgrade(cfg, "head")

    baseline_path = Path("datasets/processed/cafe-stories/menu.json")
    baseline = RestaurantMenu.model_validate_json(baseline_path.read_text(encoding="utf-8"))

    engine = create_db_engine(settings)
    factory = create_session_factory(engine)
    slug = f"cafe-stories-eval-{uuid.uuid4().hex[:6]}"
    other_slug = f"other-rest-{uuid.uuid4().hex[:6]}"

    with session_scope(factory) as s:
        svc = MenuLifecycleService(s)
        rest = svc.create_restaurant(name="Cafe Stories (Eval)", slug=slug, currency="INR")
        other = svc.create_restaurant(name="Other Restaurant", slug=other_slug, currency="INR")
        menu = svc.create_menu(restaurant_id=rest.id, name="Main Menu")

        # Align restaurant_id to persistent UUID for DB snapshot
        fixture_menu = baseline.model_copy(deep=True, update={"restaurant_id": str(rest.id)})
        rev1 = svc.persist_draft_revision(
            restaurant_id=rest.id,
            menu_id=menu.id,
            menu_snapshot=fixture_menu,
            change_reason="Initial 273-item Cafe Stories fixture import",
        )
        idx_rows = svc.item_index.list_for_revision(restaurant_id=rest.id, revision_id=rev1.id)

        # Simulated price update via persisted change set (Chicken Burger 110 -> 120)
        rev1_menu = RestaurantMenu.model_validate(rev1.snapshot)
        updated_draft = svc.apply_manual_updates(
            restaurant_id=rest.id,
            menu_id=menu.id,
            operations=[UpdatePriceOp(item_id="item_chicken_burger", new_price=Decimal("120.00"))],
            expected_revision_number=rev1.revision_number,
        )
        rev1_reloaded = svc.revisions.get_by_id(restaurant_id=rest.id, menu_id=menu.id, revision_id=rev1.id)

        # Simulated review + publish of rev 2
        rev3_pub = svc.review_and_approve_revision(
            restaurant_id=rest.id,
            menu_id=menu.id,
            revision_id=updated_draft.id,
            reviewer="eval_simulator",
            allow_unresolved_ambiguities=True,
        )
        svc.publish_revision(restaurant_id=rest.id, menu_id=menu.id, revision_id=rev3_pub.id)
        published = svc.get_published_menu(restaurant_id=rest.id, menu_id=menu.id)
        cb_pub = next(i for i in published.all_items() if i.item_id == "item_chicken_burger")

        # Rollback to rev 1
        rev4_rb = svc.rollback_to_revision(
            restaurant_id=rest.id, menu_id=menu.id, target_revision_id=rev1.id
        )

        # Idempotent change set
        cs = compare_menus(
            RestaurantMenu.model_validate(rev4_rb.snapshot),
            fixture_menu,
            mode=IngestionMode.MERGE_UPDATE,
        )
        approve_all_valid(cs)
        cs_rec = svc.persist_change_set(
            restaurant_id=rest.id, menu_id=menu.id, change_set=cs, idempotency_key="eval-idem"
        )
        r_a, already_a = svc.apply_persisted_change_set(
            restaurant_id=rest.id, menu_id=menu.id, change_set_record_id=cs_rec.id, updated_change_set=cs
        )
        r_b, already_b = svc.apply_persisted_change_set(
            restaurant_id=rest.id, menu_id=menu.id, change_set_record_id=cs_rec.id
        )

        # Stale update rejected
        stale_rejected = False
        try:
            svc.apply_manual_updates(
                restaurant_id=rest.id,
                menu_id=menu.id,
                operations=[UpdatePriceOp(item_id="item_chicken_burger", new_price=Decimal("130.00"))],
                expected_revision_number=rev1.revision_number,
            )
        except ConcurrencyConflictError:
            stale_rejected = True

        # Isolation check
        isolated = svc.menus.get(restaurant_id=other.id, menu_id=menu.id) is None

        report = {
            "rev1_items_indexed": len(idx_rows),
            "rev1_preserved_immutable": rev1_reloaded.content_hash == rev1.content_hash,
            "published_chicken_burger_price": str(cb_pub.base_price),
            "rollback_revision_number": rev4_rb.revision_number,
            "idempotent_first_applied": not already_a,
            "idempotent_second_reused": already_b and (r_a.id == r_b.id),
            "stale_update_rejected": stale_rejected,
            "tenant_isolated": isolated,
        }

    engine.dispose()
    out_path = Path("datasets/processed/cafe-stories/phase2a_evaluation_report.json")
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    print(json.dumps(run_db_evaluation(), indent=2))
