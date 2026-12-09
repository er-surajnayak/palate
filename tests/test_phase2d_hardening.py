"""Phase 2D backend hardening regression tests.

Covers:
1. UpdateItemDetailsOp (description, portion_size, dietary_type, ingredients, allergen_info, explicitly_cleared_fields)
2. POST /api/v1/auth/logout calling SupabaseAuthClient.sign_out
3. Live availability publish syncing to pending draft so subsequent draft publish preserves live availability
4. Public menu resolution when a restaurant has multiple menus (e.g. one unpublished, one published)
5. PALATE_ENV=production blocking dev-auth even when PALATE_ENABLE_DEV_AUTH=true
"""

from __future__ import annotations

from decimal import Decimal
import os
import time
import uuid

from alembic import command
from alembic.config import Config
from cryptography.hazmat.primitives.asymmetric import rsa
from dotenv import dotenv_values
from fastapi.testclient import TestClient
import jwt
import pytest

from backend.app.api.main import create_app
from backend.app.auth.jwt_verifier import AuthenticationError, VerifiedTokenClaims
from backend.app.core.config import Settings
from backend.app.db.session import create_db_engine, create_session_factory, session_scope
from backend.app.storage import LocalObjectStorage
from backend.app.workers.ingestion_worker import IngestionJobWorker

_DOTENV = dotenv_values(".env") if os.path.exists(".env") else {}
TEST_DB_URL = os.getenv("TEST_DATABASE_URL") or _DOTENV.get("TEST_DATABASE_URL", "")
if TEST_DB_URL and "localhost" not in TEST_DB_URL and "127.0.0.1" not in TEST_DB_URL:
    if os.getenv("ALLOW_HOSTED_TEST_DB") != "1":
        raise RuntimeError(
            "Refusing to run integration tests against non-local database without ALLOW_HOSTED_TEST_DB=1."
        )

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL.startswith("postgresql"),
    reason="PostgreSQL TEST_DATABASE_URL not configured; skipping Phase 2D API integration tests.",
)


class RS256TestVerifier:
    def __init__(self, public_key, issuer: str = "https://test.supabase.co/auth/v1", audience: str = "authenticated") -> None:
        self.public_key = public_key
        self.issuer = issuer
        self.audience = audience

    def verify(self, token: str) -> VerifiedTokenClaims:
        try:
            payload = jwt.decode(
                token,
                self.public_key,
                algorithms=["RS256"],
                audience=self.audience,
                issuer=self.issuer,
                options={
                    "verify_signature": True,
                    "verify_exp": True,
                    "verify_aud": True,
                    "verify_iss": True,
                    "require": ["exp", "sub", "aud", "iss"],
                },
            )
        except jwt.InvalidTokenError as exc:
            raise AuthenticationError(f"Invalid access token: {exc}") from exc

        return VerifiedTokenClaims(
            user_id=uuid.UUID(payload["sub"]),
            email=payload.get("email"),
            role=payload.get("role"),
            raw_claims=payload,
        )


class SpyAuthClient:
    def __init__(self) -> None:
        self.signed_out_tokens: list[str] = []

    def sign_out(self, access_token: str) -> None:
        self.signed_out_tokens.append(access_token)


def _mint_token(private_key, user_id: uuid.UUID, email: str) -> str:
    now = int(time.time())
    return jwt.encode(
        {
            "sub": str(user_id),
            "email": email,
            "aud": "authenticated",
            "iss": "https://test.supabase.co/auth/v1",
            "iat": now,
            "exp": now + 3600,
        },
        private_key,
        algorithm="RS256",
    )


@pytest.fixture(scope="module")
def rsa_keys():
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return priv, priv.public_key()


@pytest.fixture(scope="module")
def pg_factory():
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", TEST_DB_URL)
    command.upgrade(cfg, "head")
    engine = create_db_engine(Settings(DATABASE_URL=TEST_DB_URL))
    yield create_session_factory(engine)
    engine.dispose()


def _create_client(pg_factory, rsa_keys, tmp_path, *, palate_env: str = "local", enable_dev_auth: bool = False):
    _, pub = rsa_keys
    settings = Settings(
        DATABASE_URL=TEST_DB_URL,
        PALATE_ENV=palate_env,
        PALATE_ENABLE_DEV_AUTH=enable_dev_auth,
        SUPABASE_PROJECT_REF="",
        SUPABASE_URL="https://test.supabase.co",
        LOCAL_STORAGE_DIR=str(tmp_path / "storage"),
    )
    storage = LocalObjectStorage(tmp_path / "storage")
    app = create_app(
        settings=settings,
        session_factory=pg_factory,
        token_verifier=RS256TestVerifier(pub),
        object_storage=storage,
    )
    return TestClient(app), app, storage


def _seed_menu_with_initial_draft(
    client: TestClient,
    pg_factory,
    storage: LocalObjectStorage,
    headers: dict[str, str],
    restaurant_id: str,
    menu_id: str,
    csv_text: str = "Category,Name,Price\nMains,Seed Item,100.00\n",
):
    up = client.post(
        f"/api/v1/restaurants/{restaurant_id}/menus/{menu_id}/ingestion-jobs",
        headers={**headers, "Idempotency-Key": f"seed-{uuid.uuid4().hex}"},
        files={"files": ("seed.csv", csv_text.encode("utf-8"), "text/csv")},
        data={"mode": "create_new"},
    )
    assert up.status_code == 202, up.text
    worker = IngestionJobWorker(storage=storage)
    with session_scope(pg_factory) as s:
        processed = worker.run_once(s)
        assert processed is not None and processed.status == "completed"
    draft = client.get(f"/api/v1/restaurants/{restaurant_id}/menus/{menu_id}/draft", headers=headers)
    assert draft.status_code == 200, draft.text
    return draft.json()


def _seed_restaurant_and_menu(
    client: TestClient,
    pg_factory,
    storage: LocalObjectStorage,
    headers: dict[str, str],
    slug_prefix: str = "p2d",
):
    slug = f"{slug_prefix}-{uuid.uuid4().hex[:8]}"
    r_resp = client.post(
        "/api/v1/restaurants",
        headers=headers,
        json={"name": "Phase 2D Bistro", "slug": slug, "currency": "INR", "timezone": "Asia/Kolkata"},
    )
    assert r_resp.status_code == 201, r_resp.text
    restaurant_id = r_resp.json()["id"]

    m_resp = client.post(
        f"/api/v1/restaurants/{restaurant_id}/menus",
        headers=headers,
        json={"name": "Main Menu"},
    )
    assert m_resp.status_code == 201, m_resp.text
    menu_id = m_resp.json()["id"]
    draft = _seed_menu_with_initial_draft(client, pg_factory, storage, headers, restaurant_id, menu_id)
    return restaurant_id, slug, menu_id, draft["revision_number"]


def test_update_item_details_op_and_clear(pg_factory, rsa_keys, tmp_path):
    priv, _ = rsa_keys
    client, _, storage = _create_client(pg_factory, rsa_keys, tmp_path)
    uid = uuid.uuid4()
    token = _mint_token(priv, uid, f"owner-{uid.hex[:6]}@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    restaurant_id, _, menu_id, rev_num = _seed_restaurant_and_menu(client, pg_factory, storage, headers)

    # Create an item with unspecified dietary (must default to unknown)
    op_create = client.post(
        f"/api/v1/restaurants/{restaurant_id}/menus/{menu_id}/operations",
        headers=headers,
        json={
            "expected_revision_number": rev_num,
            "change_reason": "Add initial item",
            "operations": [
                {
                    "op_type": "create_item",
                    "category_name": "Mains",
                    "item": {
                        "item_id": "item_masala_dosa",
                        "original_name": "Masala Dosa",
                        "normalised_name": "masala dosa",
                        "base_price": "120.00",
                        "currency": "INR",
                        "source": {"image_filename": "manual_entry", "page_number": 1},
                    },
                }
            ],
        },
    )
    assert op_create.status_code == 200, op_create.text
    rev_num = op_create.json()["revision_number"]

    draft_resp = client.get(f"/api/v1/restaurants/{restaurant_id}/menus/{menu_id}/draft", headers=headers)
    assert draft_resp.status_code == 200
    item = next(
        i
        for c in draft_resp.json()["snapshot"]["categories"]
        for i in c["items"]
        if i["original_name"] == "Masala Dosa"
    )
    assert item["dietary_type"] == "unknown"
    item_id = item["item_id"]

    # Apply UpdateItemDetailsOp
    op_details = client.post(
        f"/api/v1/restaurants/{restaurant_id}/menus/{menu_id}/operations",
        headers=headers,
        json={
            "expected_revision_number": rev_num,
            "change_reason": "Add description, ingredients, and allergen metadata",
            "operations": [
                {
                    "op_type": "update_item_details",
                    "item_id": item_id,
                    "description": "Crispy rice crepe with spiced potato filling",
                    "portion_size": "Regular (1 pc)",
                    "dietary_type": "vegan",
                    "ingredients": ["rice", "urad dal", "potato"],
                    "allergen_info": {
                        "declared_allergens": ["mustard"],
                        "status": "stated",
                    },
                }
            ],
        },
    )
    assert op_details.status_code == 200, op_details.text
    rev_num = op_details.json()["revision_number"]

    draft_after = client.get(f"/api/v1/restaurants/{restaurant_id}/menus/{menu_id}/draft", headers=headers).json()
    updated = next(
        i
        for c in draft_after["snapshot"]["categories"]
        for i in c["items"]
        if i["item_id"] == item_id
    )
    assert updated["description"] == "Crispy rice crepe with spiced potato filling"
    assert updated["portion_size"] == "Regular (1 pc)"
    assert updated["dietary_type"] == "vegan"
    assert updated["ingredients"] == ["rice", "urad dal", "potato"]
    assert updated["allergen_info"]["declared_allergens"] == ["mustard"]
    assert updated["allergen_info"]["status"] == "stated"

    # Explicitly clear description and portion_size
    op_clear = client.post(
        f"/api/v1/restaurants/{restaurant_id}/menus/{menu_id}/operations",
        headers=headers,
        json={
            "expected_revision_number": rev_num,
            "change_reason": "Clear portion_size",
            "operations": [
                {
                    "op_type": "update_item_details",
                    "item_id": item_id,
                    "explicitly_cleared_fields": ["portion_size"],
                }
            ],
        },
    )
    assert op_clear.status_code == 200, op_clear.text
    draft_cleared = client.get(f"/api/v1/restaurants/{restaurant_id}/menus/{menu_id}/draft", headers=headers).json()
    cleared_item = next(
        i
        for c in draft_cleared["snapshot"]["categories"]
        for i in c["items"]
        if i["item_id"] == item_id
    )
    assert cleared_item["portion_size"] is None
    assert cleared_item["description"] == "Crispy rice crepe with spiced potato filling"


def test_logout_revokes_token_via_auth_client(pg_factory, rsa_keys, tmp_path):
    priv, _ = rsa_keys
    client, app, _ = _create_client(pg_factory, rsa_keys, tmp_path)
    spy = SpyAuthClient()
    app.state.auth_client = spy

    uid = uuid.uuid4()
    token = _mint_token(priv, uid, f"logout-{uid.hex[:6]}@example.com")
    resp = client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "signed_out"
    assert spy.signed_out_tokens == [token]


def test_live_availability_syncs_to_pending_draft(pg_factory, rsa_keys, tmp_path):
    priv, _ = rsa_keys
    client, _, storage = _create_client(pg_factory, rsa_keys, tmp_path)
    uid = uuid.uuid4()
    token = _mint_token(priv, uid, f"avail-{uid.hex[:6]}@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    restaurant_id, slug, menu_id, rev_num = _seed_restaurant_and_menu(
        client, pg_factory, storage, headers, slug_prefix="avail"
    )

    # Add item, approve, and publish
    op_create = client.post(
        f"/api/v1/restaurants/{restaurant_id}/menus/{menu_id}/operations",
        headers=headers,
        json={
            "expected_revision_number": rev_num,
            "change_reason": "Add Cold Coffee",
            "operations": [
                {
                    "op_type": "create_item",
                    "category_name": "Beverages",
                    "item": {
                        "item_id": "item_cold_coffee",
                        "original_name": "Cold Coffee",
                        "normalised_name": "cold coffee",
                        "base_price": "140.00",
                        "currency": "INR",
                        "source": {"image_filename": "manual_entry", "page_number": 1},
                    },
                }
            ],
        },
    )
    assert op_create.status_code == 200
    draft_rev_id = op_create.json()["id"]
    draft_snap = client.get(f"/api/v1/restaurants/{restaurant_id}/menus/{menu_id}/draft", headers=headers).json()["snapshot"]
    item_id = next(
        i["item_id"]
        for c in draft_snap["categories"]
        for i in c["items"]
        if i["original_name"] == "Cold Coffee"
    )

    rev_app1 = client.post(
        f"/api/v1/restaurants/{restaurant_id}/menus/{menu_id}/revisions/{draft_rev_id}/review",
        headers=headers,
        json={"allow_unresolved_ambiguities": True},
    )
    assert rev_app1.status_code == 200, rev_app1.text
    pub1 = client.post(
        f"/api/v1/restaurants/{restaurant_id}/menus/{menu_id}/revisions/{rev_app1.json()['id']}/publish",
        headers=headers,
        json={"publish_note": "Initial publish"},
    )
    assert pub1.status_code == 200, pub1.text

    # Make a separate draft edit (creates a pending draft ahead of published)
    op_rename = client.post(
        f"/api/v1/restaurants/{restaurant_id}/menus/{menu_id}/operations",
        headers=headers,
        json={
            "expected_revision_number": rev_app1.json()["revision_number"],
            "change_reason": "Rename in draft",
            "operations": [
                {
                    "op_type": "rename_item",
                    "item_id": item_id,
                    "new_original_name": "Classic Cold Coffee",
                }
            ],
        },
    )
    assert op_rename.status_code == 200
    pending_draft_id = op_rename.json()["id"]

    # Toggle live availability to unavailable
    avail_resp = client.post(
        f"/api/v1/restaurants/{restaurant_id}/menus/{menu_id}/availability/publish",
        headers=headers,
        json={"updates": [{"item_id": item_id, "availability": "unavailable"}]},
    )
    assert avail_resp.status_code == 200, avail_resp.text

    # Public menu should immediately show unavailable
    pub_menu = client.get(f"/api/v1/public/restaurants/{slug}/menu").json()
    cc_pub = next(
        i for c in pub_menu["categories"] for i in c["items"] if i["item_id"] == item_id
    )
    assert cc_pub["availability"] == "unavailable"

    # Now fetch the current draft (which has live availability synced) and approve & publish it
    synced_draft_id = client.get(f"/api/v1/restaurants/{restaurant_id}/menus/{menu_id}/draft", headers=headers).json()["id"]
    rev_app2 = client.post(
        f"/api/v1/restaurants/{restaurant_id}/menus/{menu_id}/revisions/{synced_draft_id}/review",
        headers=headers,
        json={"allow_unresolved_ambiguities": True},
    )
    assert rev_app2.status_code == 200, rev_app2.text
    pub2 = client.post(
        f"/api/v1/restaurants/{restaurant_id}/menus/{menu_id}/revisions/{rev_app2.json()['id']}/publish",
        headers=headers,
        json={"publish_note": "Publish renamed draft"},
    )
    assert pub2.status_code == 200, pub2.text

    pub_menu_after = client.get(f"/api/v1/public/restaurants/{slug}/menu").json()
    pub_item_after = next(
        i for c in pub_menu_after["categories"] for i in c["items"] if i["item_id"] == item_id
    )
    assert pub_item_after["name"] == "Classic Cold Coffee"
    assert pub_item_after["availability"] == "unavailable"


def test_public_menu_resolution_with_multiple_menus(pg_factory, rsa_keys, tmp_path):
    priv, _ = rsa_keys
    client, _, storage = _create_client(pg_factory, rsa_keys, tmp_path)
    uid = uuid.uuid4()
    token = _mint_token(priv, uid, f"multi-{uid.hex[:6]}@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    # First menu remains unpublished
    restaurant_id, slug, _unpublished_menu_id, _ = _seed_restaurant_and_menu(
        client, pg_factory, storage, headers, slug_prefix="multi"
    )

    # Second menu gets an item and is published
    m2 = client.post(
        f"/api/v1/restaurants/{restaurant_id}/menus",
        headers=headers,
        json={"name": "Dinner Menu"},
    )
    assert m2.status_code == 201
    menu2_id = m2.json()["id"]
    draft2 = _seed_menu_with_initial_draft(
        client,
        pg_factory,
        storage,
        headers,
        restaurant_id,
        menu2_id,
        csv_text="Category,Name,Price\nDinner,Paneer Tikka,260.00\n",
    )
    app2 = client.post(
        f"/api/v1/restaurants/{restaurant_id}/menus/{menu2_id}/revisions/{draft2['id']}/review",
        headers=headers,
        json={"allow_unresolved_ambiguities": True},
    )
    assert app2.status_code == 200, app2.text
    pub = client.post(
        f"/api/v1/restaurants/{restaurant_id}/menus/{menu2_id}/revisions/{app2.json()['id']}/publish",
        headers=headers,
        json={"publish_note": "Publish dinner menu"},
    )
    assert pub.status_code == 200, pub.text

    # Public endpoint must resolve the published Dinner Menu cleanly
    pub_resp = client.get(f"/api/v1/public/restaurants/{slug}/menu")
    assert pub_resp.status_code == 200, pub_resp.text
    body = pub_resp.json()
    assert body["menu_name"] == "Dinner Menu"
    assert body["categories"][0]["items"][0]["name"] == "Paneer Tikka"


def test_production_env_blocks_dev_auth(pg_factory, rsa_keys, tmp_path):
    client, _, _ = _create_client(pg_factory, rsa_keys, tmp_path, palate_env="production", enable_dev_auth=True)
    mode = client.get("/api/v1/auth/mode")
    assert mode.status_code == 200
    assert mode.json()["dev_auth_enabled"] is False
    assert mode.json()["mode"] == "live"

    login = client.post("/api/v1/auth/dev-login", json={"email": "hacker@example.com"})
    assert login.status_code == 404
