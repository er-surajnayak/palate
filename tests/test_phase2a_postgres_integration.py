"""PostgreSQL integration tests for Phase 2A (requires DATABASE_URL pointing to PostgreSQL)."""

from decimal import Decimal
import os
import uuid

from alembic import command
from alembic.config import Config
from dotenv import dotenv_values
import pytest

from backend.app.core.config import Settings
from backend.app.db.session import create_db_engine, create_session_factory, session_scope
from backend.app.schemas.menu import (
    AvailabilityStatus,
    DietaryType,
    FieldProvenance,
    MenuCategory,
    MenuItem,
    MenuReviewStatus,
    RestaurantMenu,
    SourceReference,
    VerificationStatus,
)
from backend.app.schemas.updates import IngestionMode, UpdatePriceOp
from backend.app.services.ingestion.change_applier import approve_all_valid
from backend.app.services.ingestion.comparator import compare_menus
from backend.app.services.persistence import ConcurrencyConflictError, MenuLifecycleService

_DOTENV = dotenv_values(".env") if os.path.exists(".env") else {}
DATABASE_URL = (
    os.getenv("TEST_DATABASE_URL")
    or _DOTENV.get("TEST_DATABASE_URL", "")
    or ""
)
if DATABASE_URL and "localhost" not in DATABASE_URL and "127.0.0.1" not in DATABASE_URL:
    if os.getenv("ALLOW_HOSTED_TEST_DB") != "1":
        raise RuntimeError(
            "Refusing to run integration tests against non-local database without ALLOW_HOSTED_TEST_DB=1."
        )
pytestmark = pytest.mark.skipif(
    not DATABASE_URL.startswith("postgresql"),
    reason="PostgreSQL TEST_DATABASE_URL not configured; skipping live PostgreSQL integration tests.",
)


@pytest.fixture(scope="module")
def pg_session_factory():
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", DATABASE_URL)
    command.upgrade(cfg, "head")
    engine = create_db_engine(Settings(DATABASE_URL=DATABASE_URL))
    factory = create_session_factory(engine)
    yield factory
    engine.dispose()


def _sample_menu(restaurant_id: str, name: str = "Cafe Test") -> RestaurantMenu:
    return RestaurantMenu(
        restaurant_id=restaurant_id,
        restaurant_name=name,
        currency="INR",
        categories=[
            MenuCategory(
                category_id="cat_unicode",
                original_name="पेय पदार्थ",
                normalised_name="पेय पदार्थ",
                items=[
                    MenuItem(
                        item_id="chicken_burger",
                        original_name="Chicken Burger",
                        normalised_name="Chicken Burger",
                        base_price=Decimal("110.00"),
                        dietary_type=DietaryType.NON_VEG,
                        field_provenance={
                            "dietary_type": FieldProvenance(verification_status=VerificationStatus.VERIFIED)
                        },
                        source=SourceReference(image_filename="p1.png", page_number=1),
                    )
                ],
            )
        ],
    )


def test_full_postgres_lifecycle_isolation_concurrency_and_idempotency(pg_session_factory) -> None:
    slug_a = f"rest-a-{uuid.uuid4().hex[:6]}"
    slug_b = f"rest-b-{uuid.uuid4().hex[:6]}"

    with session_scope(pg_session_factory) as s:
        svc = MenuLifecycleService(s)
        rest_a = svc.create_restaurant(name="Restaurant A", slug=slug_a)
        rest_b = svc.create_restaurant(name="Restaurant B", slug=slug_b)
        menu_a = svc.create_menu(restaurant_id=rest_a.id, name="Main Menu")

        rev1 = svc.persist_draft_revision(
            restaurant_id=rest_a.id,
            menu_id=menu_a.id,
            menu_snapshot=_sample_menu(str(rest_a.id), "Restaurant A"),
            change_reason="Initial import",
        )
        assert rev1.revision_number == 1

        # Verify index consistency & Decimal precision
        idx_rows = svc.item_index.list_for_revision(restaurant_id=rest_a.id, revision_id=rev1.id)
        assert len(idx_rows) == 1
        assert idx_rows[0].base_price == Decimal("110.00")
        assert idx_rows[0].category_name == "पेय पदार्थ"

        # Tenant isolation: Restaurant B cannot access Restaurant A's menu or revisions
        assert svc.menus.get(restaurant_id=rest_b.id, menu_id=menu_a.id) is None
        assert svc.get_revision_history(restaurant_id=rest_b.id, menu_id=menu_a.id) == []

        # Approve & publish rev 1 (creates rev 2 REVIEWED)
        rev2_reviewed = svc.review_and_approve_revision(
            restaurant_id=rest_a.id,
            menu_id=menu_a.id,
            revision_id=rev1.id,
            reviewer="qa_tester",
            allow_unresolved_ambiguities=True,
        )
        svc.publish_revision(restaurant_id=rest_a.id, menu_id=menu_a.id, revision_id=rev2_reviewed.id)

        # New draft edit (rev 3) must NOT disturb published rev 2
        rev3_draft = svc.apply_manual_updates(
            restaurant_id=rest_a.id,
            menu_id=menu_a.id,
            operations=[UpdatePriceOp(item_id="chicken_burger", new_price=Decimal("120.00"))],
            expected_revision_number=rev2_reviewed.revision_number,
        )
        assert rev3_draft.revision_number == 3
        pub_menu = svc.get_published_menu(restaurant_id=rest_a.id, menu_id=menu_a.id)
        assert pub_menu.all_items()[0].base_price == Decimal("110.00")

        # Stale optimistic concurrency check fails
        with pytest.raises(ConcurrencyConflictError):
            svc.apply_manual_updates(
                restaurant_id=rest_a.id,
                menu_id=menu_a.id,
                operations=[UpdatePriceOp(item_id="chicken_burger", new_price=Decimal("130.00"))],
                expected_revision_number=rev2_reviewed.revision_number,
            )

        # Persistent change-set idempotency
        current_draft = RestaurantMenu.model_validate(rev3_draft.snapshot)
        incoming = _sample_menu(str(rest_a.id), "Restaurant A")
        incoming.categories[0].items.append(
            MenuItem(
                item_id="paneer_roll",
                original_name="Paneer Roll",
                normalised_name="paneer roll",
                base_price=Decimal("125.00"),
                dietary_type=DietaryType.VEG,
                availability=AvailabilityStatus.AVAILABLE,
                source=SourceReference(image_filename="update.jpg", page_number=1),
            )
        )
        cs = compare_menus(current_draft, incoming, mode=IngestionMode.MERGE_UPDATE)
        assert approve_all_valid(cs) == 1
        cs_rec = svc.persist_change_set(
            restaurant_id=rest_a.id, menu_id=menu_a.id, change_set=cs, idempotency_key="idem-1"
        )
        rev4, already1 = svc.apply_persisted_change_set(
            restaurant_id=rest_a.id, menu_id=menu_a.id, change_set_record_id=cs_rec.id, updated_change_set=cs
        )
        rev4_again, already2 = svc.apply_persisted_change_set(
            restaurant_id=rest_a.id, menu_id=menu_a.id, change_set_record_id=cs_rec.id
        )
        assert already1 is False
        assert already2 is True
        assert rev4.id == rev4_again.id

        # Rollback creates a new auditable revision without deleting history
        rev5_rb = svc.rollback_to_revision(
            restaurant_id=rest_a.id, menu_id=menu_a.id, target_revision_id=rev2_reviewed.id
        )
        assert rev5_rb.revision_number == 5
        assert len(svc.get_revision_history(restaurant_id=rest_a.id, menu_id=menu_a.id)) == 5
