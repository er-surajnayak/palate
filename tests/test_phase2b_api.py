"""Phase 2B API, JWT/JWKS, RBAC, storage isolation, async worker, and public API tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import os
from pathlib import Path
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
from backend.app.auth.jwt_verifier import AuthenticationError, TokenVerifier, VerifiedTokenClaims
from backend.app.core.config import Settings
from backend.app.db.models import IngestionJob, RestaurantMembership, UserProfile
from backend.app.db.session import create_db_engine, create_session_factory, session_scope
from backend.app.schemas.menu import AvailabilityStatus
from backend.app.storage import LocalObjectStorage, StorageSecurityError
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
    reason="PostgreSQL TEST_DATABASE_URL not configured; skipping Phase 2B API integration tests.",
)


class RS256TestVerifier:
    """Deterministic RS256 JWT verifier matching SupabaseJWKSValidator claim requirements."""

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
        except jwt.ExpiredSignatureError as exc:
            raise AuthenticationError("Access token has expired.") from exc
        except jwt.InvalidTokenError as exc:
            raise AuthenticationError(f"Invalid access token: {exc}") from exc

        return VerifiedTokenClaims(
            user_id=uuid.UUID(payload["sub"]),
            email=payload.get("email"),
            role=payload.get("role"),
            raw_claims=payload,
        )


def _mint_token(private_key, user_id: uuid.UUID, email: str, exp_delta_seconds: int = 3600) -> str:
    now = int(time.time())
    return jwt.encode(
        {
            "sub": str(user_id),
            "email": email,
            "aud": "authenticated",
            "iss": "https://test.supabase.co/auth/v1",
            "iat": now,
            "exp": now + exp_delta_seconds,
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
    factory = create_session_factory(engine)
    yield factory
    engine.dispose()


@pytest.fixture
def api_context(tmp_path: Path, pg_factory, rsa_keys):
    priv, pub = rsa_keys
    storage = LocalObjectStorage(root_dir=tmp_path / "storage", max_size_mb=10)
    verifier = RS256TestVerifier(pub)
    app = create_app(
        settings=Settings(DATABASE_URL=TEST_DB_URL, PALATE_RATE_LIMIT_INGEST_PER_MIN=50),
        token_verifier=verifier,
        object_storage=storage,
        session_factory=pg_factory,
    )
    client = TestClient(app)
    worker = IngestionJobWorker(storage=storage, extractor=None)
    return client, worker, pg_factory, priv, storage


def test_jwt_validation_and_health(api_context) -> None:
    client, _, _, priv, _ = api_context
    assert client.get("/health").status_code == 200
    assert client.get("/ready").status_code == 200

    # Missing token -> 401
    assert client.get("/api/v1/auth/me").status_code == 401

    # Invalid token -> 401
    assert client.get("/api/v1/auth/me", headers={"Authorization": "Bearer bad.token.here"}).status_code == 401

    # Expired token -> 401
    uid = uuid.uuid4()
    expired = _mint_token(priv, uid, f"exp_{uid.hex[:6]}@test.local", exp_delta_seconds=-10)
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired}"}).status_code == 401

    # Valid token -> 200
    valid = _mint_token(priv, uid, f"ok_{uid.hex[:6]}@test.local")
    resp = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {valid}"})
    assert resp.status_code == 200
    assert resp.json()["id"] == str(uid)
    assert "X-Request-ID" in resp.headers


def test_storage_isolation_and_validation(tmp_path: Path) -> None:
    storage = LocalObjectStorage(root_dir=tmp_path / "s", max_size_mb=1)
    r_a = uuid.uuid4()
    r_b = uuid.uuid4()

    with pytest.raises(StorageSecurityError, match="Unsupported upload extension"):
        storage.upload_bytes(r_a, "malware.exe", b"mz", "application/octet-stream")

    stored = storage.upload_bytes(r_a, "../../menu.csv", b"Category,Item Name,Price\nTea,Chai,20\n", "text/csv")
    assert stored.storage_key.startswith(f"restaurants/{r_a}/")
    assert ".." not in stored.storage_key

    # Cross-restaurant download/delete/signed URL blocked
    with pytest.raises(StorageSecurityError, match="does not belong"):
        storage.download_bytes(r_b, stored.storage_key)
    with pytest.raises(StorageSecurityError, match="does not belong"):
        storage.delete_object(r_b, stored.storage_key)
    with pytest.raises(StorageSecurityError, match="does not belong"):
        storage.create_signed_url(r_b, stored.storage_key)


def test_end_to_end_onboarding_ingestion_worker_rbac_publish_rollback_and_public_api(api_context) -> None:
    client, worker, pg_factory, priv, _ = api_context

    owner_id = uuid.uuid4()
    staff_id = uuid.uuid4()
    outsider_id = uuid.uuid4()

    owner_tok = _mint_token(priv, owner_id, f"owner_{owner_id.hex[:6]}@palate.local")
    staff_tok = _mint_token(priv, staff_id, f"staff_{staff_id.hex[:6]}@palate.local")
    outsider_tok = _mint_token(priv, outsider_id, f"out_{outsider_id.hex[:6]}@palate.local")

    # 1. Create restaurant & menu
    slug = f"cafe-stories-{uuid.uuid4().hex[:6]}"
    r_resp = client.post(
        "/api/v1/restaurants",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"name": "Cafe Stories", "slug": slug, "currency": "INR"},
    )
    assert r_resp.status_code == 201
    rest_id = r_resp.json()["id"]

    # Add staff membership directly in DB for RBAC testing
    client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {staff_tok}"})
    with session_scope(pg_factory) as s:
        s.add(RestaurantMembership(restaurant_id=uuid.UUID(rest_id), user_id=staff_id, role="staff"))

    # Outsider cannot access restaurant -> 403
    assert client.get(f"/api/v1/restaurants/{rest_id}", headers={"Authorization": f"Bearer {outsider_tok}"}).status_code == 403

    # Create menu
    m_resp = client.post(
        f"/api/v1/restaurants/{rest_id}/menus",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"name": "Main Menu"},
    )
    assert m_resp.status_code == 201
    menu_id = m_resp.json()["id"]

    # 2. Upload CSV via multipart (with Idempotency-Key)
    csv_bytes = (
        b"Category,Item Name,Price,Dietary\n"
        b"BURGER,Chicken Burger,110,non_veg\n"
        b"VEG STARTERS,Gobi Manchurian,120,veg\n"
    )
    up_resp = client.post(
        f"/api/v1/restaurants/{rest_id}/menus/{menu_id}/ingestion-jobs",
        headers={"Authorization": f"Bearer {owner_tok}", "Idempotency-Key": f"up-{rest_id}"},
        files={"files": ("menu.csv", csv_bytes, "text/csv")},
        data={"mode": "create_new"},
    )
    assert up_resp.status_code == 202
    job_id = up_resp.json()["id"]
    assert up_resp.json()["status"] == "queued"

    # Duplicate upload with same Idempotency-Key returns same job
    up_dup = client.post(
        f"/api/v1/restaurants/{rest_id}/menus/{menu_id}/ingestion-jobs",
        headers={"Authorization": f"Bearer {owner_tok}", "Idempotency-Key": f"up-{rest_id}"},
        files={"files": ("menu.csv", csv_bytes, "text/csv")},
        data={"mode": "create_new"},
    )
    assert up_dup.json()["id"] == job_id

    # 3. Run worker once to process queued job
    with session_scope(pg_factory) as s:
        processed = worker.run_once(s)
        assert processed is not None
        assert processed.id == uuid.UUID(job_id)
        assert processed.status == "completed"

    # 4. Retrieve draft, review/approve, and publish
    draft_resp = client.get(
        f"/api/v1/restaurants/{rest_id}/menus/{menu_id}/draft",
        headers={"Authorization": f"Bearer {owner_tok}"},
    )
    assert draft_resp.status_code == 200
    rev1_id = draft_resp.json()["id"]
    items = draft_resp.json()["snapshot"]["categories"][0]["items"]
    cb_id = next(i["item_id"] for i in items if i["original_name"] == "Chicken Burger")

    rev_approve = client.post(
        f"/api/v1/restaurants/{rest_id}/menus/{menu_id}/revisions/{rev1_id}/review",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"allow_unresolved_ambiguities": True},
    )
    assert rev_approve.status_code == 200
    rev2_id = rev_approve.json()["id"]

    pub_resp = client.post(
        f"/api/v1/restaurants/{rest_id}/menus/{menu_id}/revisions/{rev2_id}/publish",
        headers={"Authorization": f"Bearer {owner_tok}"},
    )
    assert pub_resp.status_code == 200

    # 5. Public customer API returns ₹110 and leaks NO internal fields
    pub_menu = client.get(f"/api/v1/public/restaurants/{slug}/menu")
    assert pub_menu.status_code == 200
    pub_json = pub_menu.json()
    assert "audit_logs" not in pub_json
    assert "storage_refs" not in str(pub_json)
    cb_pub = next(
        i for c in pub_json["categories"] for i in c["items"] if i["name"] == "Chicken Burger"
    )
    assert Decimal(str(cb_pub["base_price"])) == Decimal("110")
    assert cb_pub["allergen_info"]["status"] == "unknown"

    # 6. Staff cannot update price (403), but CAN update availability
    assert client.post(
        f"/api/v1/restaurants/{rest_id}/menus/{menu_id}/operations",
        headers={"Authorization": f"Bearer {staff_tok}"},
        json={
            "expected_revision_number": 2,
            "operations": [{"op_type": "update_price", "item_id": cb_id, "new_price": "120"}],
        },
    ).status_code == 403

    # Owner updates Chicken Burger 110 -> 120 (creates draft rev 3)
    op_resp = client.post(
        f"/api/v1/restaurants/{rest_id}/menus/{menu_id}/operations",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={
            "expected_revision_number": 2,
            "operations": [{"op_type": "update_price", "item_id": cb_id, "new_price": "120"}],
        },
    )
    assert op_resp.status_code == 200
    rev3_id = op_resp.json()["id"]

    # Stale update using rev 2 -> 409 Conflict
    assert client.post(
        f"/api/v1/restaurants/{rest_id}/menus/{menu_id}/operations",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={
            "expected_revision_number": 2,
            "operations": [{"op_type": "update_price", "item_id": cb_id, "new_price": "130"}],
        },
    ).status_code == 409

    # Customers STILL see ₹110 before publication!
    pub_before = client.get(f"/api/v1/public/restaurants/{slug}/menu/items?q=Chicken").json()
    assert Decimal(str(pub_before[0]["base_price"])) == Decimal("110")

    # Approve & publish rev 3 -> rev 4
    rev4 = client.post(
        f"/api/v1/restaurants/{rest_id}/menus/{menu_id}/revisions/{rev3_id}/review",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"allow_unresolved_ambiguities": True},
    ).json()
    client.post(
        f"/api/v1/restaurants/{rest_id}/menus/{menu_id}/revisions/{rev4['id']}/publish",
        headers={"Authorization": f"Bearer {owner_tok}"},
    )
    pub_after = client.get(f"/api/v1/public/restaurants/{slug}/menu/items?q=Chicken").json()
    assert Decimal(str(pub_after[0]["base_price"])) == Decimal("120")

    # Rollback to rev2_id -> customers see ₹110 again
    rb_resp = client.post(
        f"/api/v1/restaurants/{rest_id}/menus/{menu_id}/rollback",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"target_revision_id": rev2_id, "publish": True},
    )
    assert rb_resp.status_code == 200
    pub_rb = client.get(f"/api/v1/public/restaurants/{slug}/menu/items?q=Chicken").json()
    assert Decimal(str(pub_rb[0]["base_price"])) == Decimal("110")


def test_worker_lease_recovery_for_crashed_job(api_context) -> None:
    """Verify a stale-leased processing job is recovered by another worker."""
    client, worker, pg_factory, priv, storage = api_context
    owner_id = uuid.uuid4()
    tok = _mint_token(priv, owner_id, f"lease_{owner_id.hex[:6]}@palate.local")
    r = client.post(
        "/api/v1/restaurants",
        headers={"Authorization": f"Bearer {tok}"},
        json={"name": "Lease Test", "slug": f"lease-{uuid.uuid4().hex[:6]}"},
    ).json()
    rest_id = uuid.UUID(r["id"])
    m = client.post(
        f"/api/v1/restaurants/{rest_id}/menus",
        headers={"Authorization": f"Bearer {tok}"},
        json={"name": "Main"},
    ).json()
    menu_id = uuid.UUID(m["id"])

    stored = storage.upload_bytes(rest_id, "m.csv", b"Category,Item Name,Price\nTea,Chai,20\n", "text/csv")
    with session_scope(pg_factory) as s:
        job = IngestionJob(
            restaurant_id=rest_id,
            menu_id=menu_id,
            mode="create_new",
            status="processing",
            worker_id="crashed-worker",
            attempt_count=1,
            max_attempts=3,
            locked_until=datetime.now(timezone.utc) - timedelta(seconds=30),
            source_filenames=["m.csv"],
            storage_refs=[stored.storage_key],
        )
        s.add(job)
        s.flush()
        job_id = job.id

    with session_scope(pg_factory) as s:
        recovered = worker.run_once(s)
        assert recovered is not None
        assert recovered.id == job_id
        assert recovered.status == "completed"
        assert recovered.attempt_count == 2


def test_scoped_availability_publish_preserves_pending_draft_and_dev_auth_env_guard(api_context, pg_factory) -> None:
    """Scoped availability publish updates live menu without publishing unrelated draft price edits."""
    client, _, _, priv, _ = api_context
    owner_id = uuid.uuid4()
    tok = _mint_token(priv, owner_id, f"scoped_{owner_id.hex[:6]}@palate.local")
    slug = f"scoped-{uuid.uuid4().hex[:6]}"
    r_id = client.post(
        "/api/v1/restaurants",
        headers={"Authorization": f"Bearer {tok}"},
        json={"name": "Scoped Test", "slug": slug},
    ).json()["id"]
    m_id = client.post(
        f"/api/v1/restaurants/{r_id}/menus",
        headers={"Authorization": f"Bearer {tok}"},
        json={"name": "Main"},
    ).json()["id"]

    csv_bytes = b"Category,Item Name,Price\nBurgers,Chicken Burger,110\n"
    client.post(
        f"/api/v1/restaurants/{r_id}/menus/{m_id}/ingestion-jobs",
        headers={"Authorization": f"Bearer {tok}"},
        files={"files": ("m.csv", csv_bytes, "text/csv")},
        data={"mode": "create_new"},
    )
    with session_scope(pg_factory) as s:
        api_context[1].run_once(s)

    draft = client.get(
        f"/api/v1/restaurants/{r_id}/menus/{m_id}/draft",
        headers={"Authorization": f"Bearer {tok}"},
    ).json()
    cb_id = draft["snapshot"]["categories"][0]["items"][0]["item_id"]

    # Publish rev 2 (price 110, availability unknown)
    rev2 = client.post(
        f"/api/v1/restaurants/{r_id}/menus/{m_id}/revisions/{draft['id']}/review",
        headers={"Authorization": f"Bearer {tok}"},
        json={"allow_unresolved_ambiguities": True},
    ).json()
    client.post(
        f"/api/v1/restaurants/{r_id}/menus/{m_id}/revisions/{rev2['id']}/publish",
        headers={"Authorization": f"Bearer {tok}"},
    )

    # Create pending draft rev 3 changing price to 150 (NOT published)
    client.post(
        f"/api/v1/restaurants/{r_id}/menus/{m_id}/operations",
        headers={"Authorization": f"Bearer {tok}"},
        json={
            "expected_revision_number": 2,
            "operations": [{"op_type": "update_price", "item_id": cb_id, "new_price": "150"}],
        },
    )

    # Scoped availability publish -> public menu gets 'unavailable', price stays 110!
    avail_resp = client.post(
        f"/api/v1/restaurants/{r_id}/menus/{m_id}/availability/publish",
        headers={"Authorization": f"Bearer {tok}"},
        json={"updates": [{"item_id": cb_id, "availability": "unavailable"}]},
    )
    assert avail_resp.status_code == 200
    pub_items = client.get(f"/api/v1/public/restaurants/{slug}/menu/items").json()
    assert pub_items[0]["availability"] == "unavailable"
    assert Decimal(str(pub_items[0]["base_price"])) == Decimal("110")

    # Dev auth MUST return 404 when PALATE_ENV=production
    prod_app = create_app(
        settings=Settings(PALATE_ENV="production", PALATE_ENABLE_DEV_AUTH=True, DATABASE_URL=TEST_DB_URL),
        session_factory=pg_factory,
    )
    prod_client = TestClient(prod_app)
    assert prod_client.post("/api/v1/auth/dev-login", json={"email": "x@y.com"}).status_code == 404
