"""R3.1 tests: durable embedding lifecycle, stale-revision guard, recovery, and retrieval quality."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import os
import uuid

from alembic import command
from alembic.config import Config
from dotenv import dotenv_values
import pytest
from sqlalchemy import select

from backend.app.core.config import Settings
from backend.app.db.models import EmbeddingSyncJob, MenuItemEmbedding
from backend.app.db.session import create_db_engine, create_session_factory
from backend.app.schemas.menu import (
    AvailabilityStatus,
    DietaryType,
    MenuCategory,
    MenuItem,
    RestaurantMenu,
    SourceReference,
)
from backend.app.schemas.updates import ChangeAvailabilityOp, UpdateItemDetailsOp, UpdatePriceOp
from backend.app.services.intelligence.embedding_sync import (
    compute_embedding_coverage,
    enqueue_embedding_sync_job,
    get_embedding_observability,
    process_embedding_sync_job,
)
from backend.app.services.intelligence.provider import ProviderCallResult, ProviderUnavailableError
from backend.app.services.intelligence.retrieval import filter_eligible_items, retrieve_candidates
from backend.app.services.intelligence.schemas import DiningPreferences, ExtractedTurnIntent
from backend.app.services.persistence import MenuLifecycleService

_DOTENV = dotenv_values(".env") if os.path.exists(".env") else {}
TEST_DB_URL = os.getenv("TEST_DATABASE_URL") or _DOTENV.get("TEST_DATABASE_URL", "")
if TEST_DB_URL and "localhost" not in TEST_DB_URL and "127.0.0.1" not in TEST_DB_URL:
    if os.getenv("ALLOW_HOSTED_TEST_DB") != "1":
        raise RuntimeError("Refusing non-local test DB without ALLOW_HOSTED_TEST_DB=1.")

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL.startswith("postgresql"),
    reason="PostgreSQL TEST_DATABASE_URL not configured.",
)


class _FakeEmbedProvider:
    model_name = "fake-chat"
    embedding_model = "gemini-embedding-001"

    def __init__(self, fail_mode: str | None = None) -> None:
        self.calls: list[list[str]] = []
        self.fail_mode = fail_mode

    def generate_structured(self, **kwargs) -> ProviderCallResult:
        raise NotImplementedError

    def embed_texts(self, texts: list[str]) -> tuple[list[list[float]], float]:
        self.calls.append(list(texts))
        if self.fail_mode == "429":
            raise ProviderUnavailableError("429 RESOURCE_EXHAUSTED")
        if self.fail_mode == "401":
            raise ProviderUnavailableError("401 API_KEY_INVALID")
        vecs: list[list[float]] = []
        for t in texts:
            low = t.lower()
            if any(k in low for k in ("idli", "dosa", "vada")):
                vecs.append([0.9, 0.1, 0.0, 0.0])
            elif any(k in low for k in ("mojito", "tea", "lemonade")):
                vecs.append([0.0, 0.9, 0.1, 0.0])
            else:
                vecs.append([0.1, 0.1, 0.8, 0.0])
        return vecs, 12.0


def _sample_menu(rest_id: str) -> RestaurantMenu:
    src = SourceReference(image_filename="manual", page_number=1)
    return RestaurantMenu(
        restaurant_id=rest_id,
        restaurant_name="Emb Test",
        currency="INR",
        categories=[
            MenuCategory(
                category_id="cat_tiffin",
                original_name="Tiffins",
                normalised_name="tiffins",
                items=[
                    MenuItem(
                        item_id="item_masala_dosa",
                        original_name="Masala Dosa",
                        normalised_name="masala dosa",
                        description="Crispy crepe with spiced potato",
                        base_price=Decimal("90"),
                        dietary_type=DietaryType.VEG,
                        availability=AvailabilityStatus.AVAILABLE,
                        source=src,
                    ),
                    MenuItem(
                        item_id="item_idli_sambar",
                        original_name="Idli Sambar",
                        normalised_name="idli sambar",
                        description="Steamed rice cakes with lentil soup",
                        base_price=Decimal("60"),
                        dietary_type=DietaryType.VEG,
                        availability=AvailabilityStatus.AVAILABLE,
                        source=src,
                    ),
                    MenuItem(
                        item_id="item_medu_vada",
                        original_name="Medu Vada",
                        normalised_name="medu vada",
                        description="Savory fried lentil donuts",
                        base_price=Decimal("70"),
                        dietary_type=DietaryType.VEG,
                        availability=AvailabilityStatus.AVAILABLE,
                        source=src,
                    ),
                ],
            ),
            MenuCategory(
                category_id="cat_drinks",
                original_name="Beverages",
                normalised_name="beverages",
                items=[
                    MenuItem(
                        item_id="item_mint_mojito",
                        original_name="Mint Lemonade Cooler",
                        normalised_name="mint lemonade cooler",
                        description="Refreshing chilled lemon mint drink",
                        base_price=Decimal("110"),
                        dietary_type=DietaryType.VEGAN,
                        availability=AvailabilityStatus.AVAILABLE,
                        source=src,
                    ),
                    MenuItem(
                        item_id="item_mango_lassi",
                        original_name="Mango Lassi",
                        normalised_name="mango lassi",
                        description="Sweet yogurt milk blend",
                        ingredients=["milk", "yogurt", "mango"],
                        base_price=Decimal("120"),
                        dietary_type=DietaryType.VEG,
                        availability=AvailabilityStatus.AVAILABLE,
                        source=src,
                    ),
                ],
            ),
        ],
    )


@pytest.fixture(scope="module")
def db_session_factory():
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", TEST_DB_URL)
    command.upgrade(cfg, "head")
    engine = create_db_engine(Settings(database_url=TEST_DB_URL))
    factory = create_session_factory(engine)
    yield factory
    engine.dispose()


def test_embedding_lifecycle_dedup_stale_and_retrieval(db_session_factory):
    s = db_session_factory()
    try:
        svc = MenuLifecycleService(s)
        slug = f"emb-test-{uuid.uuid4().hex[:6]}"
        rest = svc.create_restaurant(name="Emb Test", slug=slug, currency="INR")
        menu = svc.create_menu(restaurant_id=rest.id, name="Main Menu")
        snap = _sample_menu(str(rest.id))

        rev1 = svc.persist_draft_revision(
            restaurant_id=rest.id, menu_id=menu.id, menu_snapshot=snap, change_reason="init"
        )
        rev1_app = svc.review_and_approve_revision(
            restaurant_id=rest.id, menu_id=menu.id, revision_id=rev1.id, reviewer="owner@test"
        )
        svc.publish_revision(restaurant_id=rest.id, menu_id=menu.id, revision_id=rev1_app.id)
        s.commit()

        # Verify publish atomically created 1 queued job
        jobs = s.scalars(select(EmbeddingSyncJob).where(EmbeddingSyncJob.menu_id == menu.id)).all()
        assert len(jobs) == 1
        assert jobs[0].status == "queued"
        assert jobs[0].missing_items == 5

        # Concurrent enqueue does NOT duplicate
        def _enq():
            loc_s = db_session_factory()
            try:
                _, created = enqueue_embedding_sync_job(
                    loc_s,
                    restaurant_id=rest.id,
                    menu_id=menu.id,
                    revision_id=rev1_app.id,
                    revision_number=rev1_app.revision_number,
                    menu=snap,
                )
                loc_s.commit()
                return created
            finally:
                loc_s.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: _enq(), range(2)))
        assert results == [False, False]

        # Run sync with fake provider
        prov = _FakeEmbedProvider()
        done_job = process_embedding_sync_job(s, job_id=jobs[0].id, provider=prov, batch_size=50)
        s.commit()
        assert done_job is not None and done_job.status == "completed"
        assert done_job.synced_items == 5
        assert len(prov.calls) == 1

        # Price-only update + publish generates ZERO new embedding jobs/calls
        rev_price = svc.apply_manual_updates(
            restaurant_id=rest.id,
            menu_id=menu.id,
            operations=[UpdatePriceOp(item_id="item_idli_sambar", new_price=Decimal("65"))],
            expected_revision_number=rev1_app.revision_number,
        )
        rev_price_app = svc.review_and_approve_revision(
            restaurant_id=rest.id, menu_id=menu.id, revision_id=rev_price.id, reviewer="owner@test"
        )
        svc.publish_revision(restaurant_id=rest.id, menu_id=menu.id, revision_id=rev_price_app.id)
        s.commit()
        queued_after_price = s.scalars(
            select(EmbeddingSyncJob).where(EmbeddingSyncJob.menu_id == menu.id, EmbeddingSyncJob.status == "queued")
        ).all()
        assert len(queued_after_price) == 0

        # Description change triggers sync for ONLY 1 modified item
        rev_desc = svc.apply_manual_updates(
            restaurant_id=rest.id,
            menu_id=menu.id,
            operations=[
                UpdateItemDetailsOp(
                    item_id="item_idli_sambar",
                    description="Fluffy steamed rice cakes with hot sambar and coconut chutney",
                )
            ],
            expected_revision_number=rev_price_app.revision_number,
        )
        rev_desc_app = svc.review_and_approve_revision(
            restaurant_id=rest.id, menu_id=menu.id, revision_id=rev_desc.id, reviewer="owner@test"
        )
        svc.publish_revision(restaurant_id=rest.id, menu_id=menu.id, revision_id=rev_desc_app.id)
        s.commit()

        obs = get_embedding_observability(s, restaurant_id=rest.id, menu_id=menu.id)
        assert obs["total_eligible"] == 5
        assert obs["valid_embeddings"] == 4
        assert obs["stale_embeddings"] == 1
        assert obs["pending_jobs"] == 1

        # Availability-only publish keeps embeddings intact
        svc.publish_availability_updates(
            restaurant_id=rest.id,
            menu_id=menu.id,
            updates=[("item_medu_vada", AvailabilityStatus.AVAILABLE)],
        )
        s.commit()

        # Sync the 1 stale item
        q_job = s.scalar(
            select(EmbeddingSyncJob).where(EmbeddingSyncJob.menu_id == menu.id, EmbeddingSyncJob.status == "queued")
        )
        assert q_job is not None
        prov2 = _FakeEmbedProvider()
        res2 = process_embedding_sync_job(s, job_id=q_job.id, provider=prov2)
        s.commit()
        assert res2 is not None and res2.status == "completed"
        assert res2.synced_items == 1
        assert len(prov2.calls[0]) == 1

        # Stale revision guard: job pointing to rev1_app cannot overwrite current published rev
        stale_job = EmbeddingSyncJob(
            restaurant_id=rest.id,
            menu_id=menu.id,
            revision_id=rev1_app.id,
            revision_number=rev1_app.revision_number,
            embedding_model="gemini-embedding-001",
            status="queued",
        )
        s.add(stale_job)
        s.commit()
        stale_res = process_embedding_sync_job(s, job_id=stale_job.id, provider=prov2)
        assert stale_res is not None and stale_res.status == "failed"
        assert stale_res.last_error == "stale_revision"

        # Retrieval quality checks
        pub_menu = svc.get_published_menu(restaurant_id=rest.id, menu_id=menu.id)
        assert pub_menu is not None
        # 1) "Suggest South Indian food except Dosa"
        elig1 = filter_eligible_items(pub_menu, DiningPreferences(), ["dosa"])
        cands1, _, _ = retrieve_candidates(
            session=s,
            restaurant_id=rest.id,
            menu_id=menu.id,
            menu=pub_menu,
            query="Suggest South Indian food except Dosa",
            prefs=DiningPreferences(),
            intent=ExtractedTurnIntent(),
            eligible=elig1,
            provider=prov2,
        )
        names1 = [c[0].original_name for c in cands1]
        assert "Masala Dosa" not in names1
        assert "Idli Sambar" in names1

        # 2) "Suggest something refreshing without milk"
        elig2 = filter_eligible_items(pub_menu, DiningPreferences(), ["milk"])
        cands2, _, _ = retrieve_candidates(
            session=s,
            restaurant_id=rest.id,
            menu_id=menu.id,
            menu=pub_menu,
            query="Suggest something refreshing without milk",
            prefs=DiningPreferences(),
            intent=ExtractedTurnIntent(),
            eligible=elig2,
            provider=prov2,
        )
        names2 = [c[0].original_name for c in cands2]
        assert "Mango Lassi" not in names2
        assert "Mint Lemonade Cooler" in names2
    finally:
        s.close()


def test_embedding_error_handling_429_and_401(db_session_factory):
    s = db_session_factory()
    try:
        svc = MenuLifecycleService(s)
        rest = svc.create_restaurant(name="Err Test", slug=f"emb-err-{uuid.uuid4().hex[:6]}", currency="INR")
        menu = svc.create_menu(restaurant_id=rest.id, name="Main Menu")
        snap = _sample_menu(str(rest.id))
        rev1 = svc.persist_draft_revision(restaurant_id=rest.id, menu_id=menu.id, menu_snapshot=snap)
        rev1_app = svc.review_and_approve_revision(
            restaurant_id=rest.id, menu_id=menu.id, revision_id=rev1.id, reviewer="owner@test"
        )
        svc.publish_revision(restaurant_id=rest.id, menu_id=menu.id, revision_id=rev1_app.id)
        s.commit()

        job = s.scalar(select(EmbeddingSyncJob).where(EmbeddingSyncJob.menu_id == menu.id))
        assert job is not None

        # 429 transient error keeps job queued with next_retry_at
        r_429 = process_embedding_sync_job(s, job_id=job.id, provider=_FakeEmbedProvider("429"))
        s.commit()
        assert r_429 is not None and r_429.status == "queued"
        assert r_429.next_retry_at is not None

        # Reset retry window and simulate permanent 401 -> immediately failed without retrying
        r_429.next_retry_at = None
        s.commit()
        r_401 = process_embedding_sync_job(s, job_id=job.id, provider=_FakeEmbedProvider("401"))
        s.commit()
        assert r_401 is not None and r_401.status == "failed"
        assert "401" in (r_401.last_error or "")
    finally:
        s.close()
