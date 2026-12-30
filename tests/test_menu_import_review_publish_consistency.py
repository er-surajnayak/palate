"""Regression tests for CSV price_inr parsing, zero-approved apply rejection, and publish consistency."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, delete, select
from sqlalchemy.orm import sessionmaker

from alembic import command
from alembic.config import Config
from backend.app.api.main import create_app
from backend.app.auth.dev_auth import DevAuthManager
from backend.app.core.config import Settings
from backend.app.db.models import MenuItemIndex, RestaurantMembership, UserProfile
from backend.app.repositories.menu_repository import MenuItemIndexRepository
from backend.app.schemas.menu import (
    AvailabilityStatus,
    DietaryType,
    MenuCategory,
    MenuItem,
    RestaurantMenu,
    SourceReference,
)
from backend.app.schemas.updates import ApprovalStatus, IngestionMode
from backend.app.services.ingestion.adapters.tabular_adapter import TabularMenuAdapter
from backend.app.services.ingestion.change_applier import (
    apply_change_set,
    approve_all_valid,
)
from backend.app.services.ingestion.comparator import compare_menus
from backend.app.services.persistence import MenuLifecycleService


_DUMMY_CSV = """item_name,category,price_inr,description,dietary_type
Masala Dosa,South Indian,80,Crispy dosa with spiced potato filling,Vegetarian
Idli (2 pcs),South Indian,40,Two steamed idlis served with chutney,Vegetarian
Paneer Biryani,Main Course,220,Aromatic rice cooked with paneer and spices,Vegetarian
Chicken Biryani,Main Course,250,Aromatic rice cooked with chicken and spices,Non-Vegetarian
Veg Fried Rice,Chinese,140,Fried rice with mixed vegetables,Vegetarian
Paneer Tikka,Starters,180,Marinated paneer grilled with spices,Vegetarian
French Fries,Starters,100,Crispy salted potato fries,Vegetarian
Cold Coffee,Beverages,90,Chilled coffee blended with milk,Vegetarian
Peach Iced Tea,Beverages,90,Chilled peach-flavoured iced tea,Vegetarian
Gulab Jamun (2 pcs),Desserts,60,Two soft gulab jamuns,Vegetarian
"""


def _write_dummy_csv(tmp_path: Path) -> Path:
    p = tmp_path / "palate_dummy_menu.csv"
    p.write_text(_DUMMY_CSV, encoding="utf-8")
    return p


def _migrate_and_session():
    db_url = Settings().test_database_url
    if not db_url:
        pytest.skip("TEST_DATABASE_URL is not configured.")
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")
    engine = create_engine(db_url, pool_pre_ping=True)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    return engine, factory


def test_tabular_adapter_detects_price_inr_column(tmp_path: Path):
    csv_path = _write_dummy_csv(tmp_path)
    adapter = TabularMenuAdapter()
    res = adapter.ingest(csv_path)
    assert not res.mapping_previews
    items = [it for page in res.pages for cat in page.categories for it in cat.items]
    assert len(items) == 10
    prices = {it.original_name: it.base_price for it in items}
    assert prices["Masala Dosa"] == Decimal("80")
    assert prices["Idli (2 pcs)"] == Decimal("40")
    assert prices["Paneer Biryani"] == Decimal("220")
    assert prices["Chicken Biryani"] == Decimal("250")
    assert prices["Veg Fried Rice"] == Decimal("140")
    assert prices["Paneer Tikka"] == Decimal("180")
    assert prices["French Fries"] == Decimal("100")
    assert prices["Cold Coffee"] == Decimal("90")
    assert prices["Peach Iced Tea"] == Decimal("90")
    assert prices["Gulab Jamun (2 pcs)"] == Decimal("60")
    assert all(p is not None for p in prices.values())


def test_apply_change_set_rejects_zero_approved_changes(tmp_path: Path):
    existing = RestaurantMenu(
        restaurant_id="r1",
        restaurant_name="Test",
        currency="INR",
        categories=[
            MenuCategory(
                category_id="specials",
                original_name="Specials",
                normalised_name="specials",
                items=[
                    MenuItem(
                        item_id="curd_1",
                        original_name="curd",
                        normalised_name="curd",
                        base_price=Decimal("5.00"),
                        dietary_type=DietaryType.VEG,
                        availability=AvailabilityStatus.AVAILABLE,
                        source=SourceReference(image_filename="studio", page_number=1),
                    )
                ],
            )
        ],
    )
    csv_path = _write_dummy_csv(tmp_path)
    extracted = TabularMenuAdapter().ingest(csv_path)
    incoming_cats = []
    for p in extracted.pages:
        incoming_cats.extend(p.categories)
    incoming = RestaurantMenu(restaurant_id="r1", restaurant_name="Test", currency="INR", categories=incoming_cats)

    cs = compare_menus(existing, incoming, mode=IngestionMode.MERGE_UPDATE)
    assert len(cs.changes) == 10
    assert all(c.approval_status == ApprovalStatus.PENDING for c in cs.changes)

    # Zero approved changes MUST fail and MUST NOT lock change_set as applied
    res = apply_change_set(existing, cs)
    assert res.success is False
    assert res.applied_count == 0
    assert res.skipped_count == 10
    assert cs.applied is False
    assert res.new_menu is None

    # After approve_all_valid, apply succeeds and preserves existing curd (1 + 10 = 11)
    assert approve_all_valid(cs) == 10
    res_ok = apply_change_set(existing, cs)
    assert res_ok.success is True
    assert res_ok.applied_count == 10
    assert cs.applied is True
    all_names = {i.original_name for i in res_ok.new_menu.all_items()}
    assert "curd" in all_names
    assert len(all_names) == 11


def test_end_to_end_api_import_review_apply_publish_and_public_menu(tmp_path: Path):
    engine, factory = _migrate_and_session()
    session = factory()
    try:
        suffix = uuid.uuid4().hex[:8]
        owner_id = uuid.uuid4()
        owner_email = f"owner-{suffix}@palate.local"
        session.add(UserProfile(id=owner_id, email=owner_email, full_name="Owner"))
        session.flush()

        svc = MenuLifecycleService(session)
        rest = svc.create_restaurant(name=f"Consistency {suffix}", slug=f"consistency-{suffix}", currency="INR", actor=owner_email)
        from backend.app.db.models import AccountSubscription

        sub = AccountSubscription(
            id=uuid.uuid4(),
            owner_user_id=owner_id,
            plan_code="professional",
            status="active",
            pricing_status="tbd",
            version=1,
        )
        session.add(sub)
        session.flush()
        rest.account_subscription_id = sub.id
        session.add(RestaurantMembership(restaurant_id=rest.id, user_id=owner_id, role="owner"))
        menu = svc.create_menu(restaurant_id=rest.id, name="Main Menu", actor=owner_email)

        existing = RestaurantMenu(
            restaurant_id=str(rest.id),
            restaurant_name=rest.name,
            currency="INR",
            categories=[
                MenuCategory(
                    category_id="specials",
                    original_name="Specials",
                    normalised_name="specials",
                    items=[
                        MenuItem(
                            item_id="curd_1",
                            original_name="curd",
                            normalised_name="curd",
                            base_price=Decimal("5.00"),
                            dietary_type=DietaryType.VEG,
                            availability=AvailabilityStatus.AVAILABLE,
                            source=SourceReference(image_filename="studio", page_number=1),
                        )
                    ],
                )
            ],
        )
        draft_rev = svc.persist_draft_revision(
            restaurant_id=rest.id,
            menu_id=menu.id,
            menu_snapshot=existing,
            change_reason="Initial curd item",
            actor=owner_email,
        )
        persisted_existing = RestaurantMenu.model_validate(draft_rev.snapshot)

        # Build change set from palate_dummy_menu.csv
        csv_path = _write_dummy_csv(tmp_path)
        extracted = TabularMenuAdapter().ingest(csv_path)
        incoming_cats = []
        for p in extracted.pages:
            incoming_cats.extend(p.categories)
        incoming = RestaurantMenu(restaurant_id=str(rest.id), restaurant_name=rest.name, currency="INR", categories=incoming_cats)
        cs = compare_menus(persisted_existing, incoming, mode=IngestionMode.MERGE_UPDATE)
        rec = svc.persist_change_set(restaurant_id=rest.id, menu_id=menu.id, change_set=cs)
        session.commit()

        dev_mgr = DevAuthManager()
        app = create_app(
            settings=Settings(PALATE_ENV="local", PALATE_ENABLE_DEV_AUTH=True),
            token_verifier=dev_mgr,
            session_factory=factory,
        )
        app.state.dev_auth_manager = dev_mgr
        client = TestClient(app)
        hdr = {"Authorization": f"Bearer {dev_mgr.issue_token(email=owner_email, user_id=owner_id)['access_token']}"}

        # 1. Applying while all 10 are pending -> HTTP 400 (NOT silent 200!)
        r_zero = client.post(
            f"/api/v1/restaurants/{rest.id}/menus/{menu.id}/change-sets/{rec.id}/apply",
            headers=hdr,
        )
        assert r_zero.status_code == 400
        assert "no approved changes" in r_zero.json()["detail"].lower()

        # 2. Approve all valid -> apply -> verify 11 items in draft & menu_item_index
        r_app_all = client.post(
            f"/api/v1/restaurants/{rest.id}/menus/{menu.id}/change-sets/{rec.id}/approve-all",
            headers=hdr,
        )
        assert r_app_all.status_code == 200

        r_apply = client.post(
            f"/api/v1/restaurants/{rest.id}/menus/{menu.id}/change-sets/{rec.id}/apply",
            headers=hdr,
        )
        assert r_apply.status_code == 200
        rev_id = r_apply.json()["id"]

        # Mutating an already-applied change set -> HTTP 409
        r_mut = client.post(
            f"/api/v1/restaurants/{rest.id}/menus/{menu.id}/change-sets/{rec.id}/approve-all",
            headers=hdr,
        )
        assert r_mut.status_code == 409

        idx_rows = session.scalars(select(MenuItemIndex).where(MenuItemIndex.revision_id == uuid.UUID(rev_id))).all()
        assert len(idx_rows) == 11

        # 3. Review & Publish -> Public Customer Menu returns ALL 11 items with exact prices
        r_rev = client.post(
            f"/api/v1/restaurants/{rest.id}/menus/{menu.id}/revisions/{rev_id}/review",
            headers=hdr,
            json={"allow_unresolved_ambiguities": True},
        )
        assert r_rev.status_code == 200
        reviewed_id = r_rev.json()["id"]

        r_pub = client.post(
            f"/api/v1/restaurants/{rest.id}/menus/{menu.id}/revisions/{reviewed_id}/publish",
            headers=hdr,
        )
        assert r_pub.status_code == 200

        r_public = client.get(f"/api/v1/public/restaurants/{rest.slug}/menu")
        assert r_public.status_code == 200
        pub_body = r_public.json()
        pub_items = {
            it["name"]: Decimal(str(it["base_price"]))
            for c in pub_body["categories"]
            for it in c["items"]
        }
        assert len(pub_items) == 11
        assert pub_items["curd"] == Decimal("5.00")
        assert pub_items["Masala Dosa"] == Decimal("80")
        assert pub_items["Paneer Biryani"] == Decimal("220")
        assert pub_items["Chicken Biryani"] == Decimal("250")
        assert pub_items["Gulab Jamun (2 pcs)"] == Decimal("60")
    finally:
        session.close()
        engine.dispose()


def test_rebuild_for_revision_deletes_existing_rows_before_inserting():
    events: list[tuple[str, object]] = []

    class _FakeSession:
        def execute(self, stmt):
            events.append(("execute", str(stmt)))

        def flush(self):
            events.append(("flush", None))

        def add_all(self, rows):
            events.append(("add_all", len(rows)))

    rest_id = uuid.uuid4()
    menu_id = uuid.uuid4()
    rev_id = uuid.uuid4()
    menu = RestaurantMenu(
        restaurant_id=str(rest_id),
        restaurant_name="Test",
        currency="INR",
        categories=[
            MenuCategory(
                category_id="cat1",
                original_name="Mains",
                normalised_name="mains",
                items=[
                    MenuItem(
                        item_id="dosa_1",
                        original_name="Masala Dosa",
                        normalised_name="masala dosa",
                        base_price=Decimal("80.00"),
                        dietary_type=DietaryType.VEG,
                        availability=AvailabilityStatus.AVAILABLE,
                        source=SourceReference(image_filename="menu.csv", page_number=1),
                    ),
                    MenuItem(
                        item_id="idli_1",
                        original_name="Idli",
                        normalised_name="idli",
                        base_price=Decimal("40.00"),
                        dietary_type=DietaryType.VEG,
                        availability=AvailabilityStatus.AVAILABLE,
                        source=SourceReference(image_filename="menu.csv", page_number=1),
                    ),
                ],
            )
        ],
    )
    repo = MenuItemIndexRepository(_FakeSession())
    count = repo.rebuild_for_revision(
        restaurant_id=rest_id,
        menu_id=menu_id,
        revision_id=rev_id,
        menu_snapshot=menu,
    )
    assert count == 2
    assert events[0][0] == "execute"
    sql = str(events[0][1]).lower()
    assert "delete from menu_item_index" in sql
    assert "restaurant_id" in sql
    assert "revision_id" in sql
    assert events[1] == ("flush", None)
    assert events[2] == ("add_all", 2)
    assert events[3] == ("flush", None)


def test_publish_rebuilds_partial_menu_item_index_without_integrity_error():
    engine, factory = _migrate_and_session()
    session = factory()
    try:
        suffix = uuid.uuid4().hex[:8]
        owner_id = uuid.uuid4()
        owner_email = f"owner-partial-{suffix}@palate.local"
        session.add(UserProfile(id=owner_id, email=owner_email, full_name="Owner"))
        session.flush()

        svc = MenuLifecycleService(session)
        rest = svc.create_restaurant(
            name=f"PartialIdx {suffix}",
            slug=f"partial-idx-{suffix}",
            currency="INR",
            actor=owner_email,
        )
        from backend.app.db.models import AccountSubscription

        sub = AccountSubscription(
            id=uuid.uuid4(),
            owner_user_id=owner_id,
            plan_code="professional",
            status="active",
            pricing_status="tbd",
            version=1,
        )
        session.add(sub)
        session.flush()
        rest.account_subscription_id = sub.id
        session.add(RestaurantMembership(restaurant_id=rest.id, user_id=owner_id, role="owner"))
        menu = svc.create_menu(restaurant_id=rest.id, name="Main Menu", actor=owner_email)

        snapshot = RestaurantMenu(
            restaurant_id=str(rest.id),
            restaurant_name=rest.name,
            currency="INR",
            categories=[
                MenuCategory(
                    category_id="mains",
                    original_name="Mains",
                    normalised_name="mains",
                    items=[
                        MenuItem(
                            item_id="dosa_1",
                            original_name="Masala Dosa",
                            normalised_name="masala dosa",
                            base_price=Decimal("80.00"),
                            dietary_type=DietaryType.VEG,
                            availability=AvailabilityStatus.AVAILABLE,
                            source=SourceReference(image_filename="menu.csv", page_number=1),
                        ),
                        MenuItem(
                            item_id="idli_1",
                            original_name="Idli",
                            normalised_name="idli",
                            base_price=Decimal("40.00"),
                            dietary_type=DietaryType.VEG,
                            availability=AvailabilityStatus.AVAILABLE,
                            source=SourceReference(image_filename="menu.csv", page_number=1),
                        ),
                        MenuItem(
                            item_id="vada_1",
                            original_name="Medu Vada",
                            normalised_name="medu vada",
                            base_price=Decimal("50.00"),
                            dietary_type=DietaryType.VEG,
                            availability=AvailabilityStatus.AVAILABLE,
                            source=SourceReference(image_filename="menu.csv", page_number=1),
                        ),
                    ],
                )
            ],
        )
        draft_rev = svc.persist_draft_revision(
            restaurant_id=rest.id,
            menu_id=menu.id,
            menu_snapshot=snapshot,
            change_reason="Three item draft",
            actor=owner_email,
        )
        reviewed_rev = svc.review_and_approve_revision(
            restaurant_id=rest.id,
            menu_id=menu.id,
            revision_id=draft_rev.id,
            reviewer=owner_email,
            allow_unresolved_ambiguities=True,
        )
        # Seed a partial index (1 of 3 items remaining) to simulate drift before publish
        session.execute(
            delete(MenuItemIndex).where(
                MenuItemIndex.revision_id == reviewed_rev.id,
                MenuItemIndex.persistent_item_id.in_(["idli_1", "vada_1"]),
            )
        )
        session.flush()
        partial_rows = session.scalars(
            select(MenuItemIndex).where(MenuItemIndex.revision_id == reviewed_rev.id)
        ).all()
        assert [r.persistent_item_id for r in partial_rows] == ["dosa_1"]

        published_menu = svc.publish_revision(
            restaurant_id=rest.id,
            menu_id=menu.id,
            revision_id=reviewed_rev.id,
            actor=owner_email,
        )
        session.commit()
        assert published_menu.current_published_revision_id == reviewed_rev.id

        rebuilt_rows = session.scalars(
            select(MenuItemIndex).where(MenuItemIndex.revision_id == reviewed_rev.id)
        ).all()
        assert {r.persistent_item_id for r in rebuilt_rows} == {"dosa_1", "idli_1", "vada_1"}

        # Rebuilding the same revision again must remain idempotent with zero IntegrityError
        svc.item_index.rebuild_for_revision(
            restaurant_id=rest.id,
            menu_id=menu.id,
            revision_id=reviewed_rev.id,
            menu_snapshot=RestaurantMenu.model_validate(reviewed_rev.snapshot),
        )
        session.commit()
        rebuilt_again = session.scalars(
            select(MenuItemIndex).where(MenuItemIndex.revision_id == reviewed_rev.id)
        ).all()
        assert {r.persistent_item_id for r in rebuilt_again} == {"dosa_1", "idli_1", "vada_1"}
    finally:
        session.close()
        engine.dispose()
