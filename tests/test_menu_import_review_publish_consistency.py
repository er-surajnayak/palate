"""Regression tests for CSV price_inr parsing, zero-approved apply rejection, and publish consistency."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from alembic import command
from alembic.config import Config
from backend.app.api.main import create_app
from backend.app.auth.dev_auth import DevAuthManager
from backend.app.core.config import Settings
from backend.app.db.models import MenuItemIndex, RestaurantMembership, UserProfile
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
        session.add(UserProfile(id=owner_id, email=owner_email, full_name="Owner", account_role="standard"))
        session.flush()

        svc = MenuLifecycleService(session)
        rest = svc.create_restaurant(name=f"Consistency {suffix}", slug=f"consistency-{suffix}", currency="INR", actor=owner_email)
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
