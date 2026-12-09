"""Live Supabase cloud integration tests (Hosted PostgreSQL, Auth/JWKS, and private Storage).

Guarded by RUN_CLOUD_TESTS=1 and required Supabase credentials so local
`make test-integration` never mutates hosted cloud resources unexpectedly.
"""

from __future__ import annotations

from decimal import Decimal
import os
import uuid

from dotenv import dotenv_values
import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient

from sqlalchemy import text
from backend.app.api.main import create_app
from backend.app.auth.jwt_verifier import SupabaseJWKSValidator
from backend.app.auth.supabase_auth_client import SupabaseAuthClient
from backend.app.core.config import Settings
from backend.app.db.models import Restaurant, UserProfile
from backend.app.db.session import create_db_engine, create_session_factory, session_scope
from backend.app.storage.supabase_storage import SupabaseObjectStorage
from backend.app.workers.ingestion_worker import IngestionJobWorker

_DOTENV = dotenv_values(".env") if os.path.exists(".env") else {}
RUN_CLOUD_TESTS = os.getenv("RUN_CLOUD_TESTS") == "1"
SUPABASE_URL = os.getenv("SUPABASE_URL") or _DOTENV.get("SUPABASE_URL", "")
SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY") or _DOTENV.get("SUPABASE_ANON_KEY", "")
SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY") or _DOTENV.get("SUPABASE_SERVICE_ROLE_KEY", "")
SUPABASE_STORAGE_BUCKET = os.getenv("SUPABASE_STORAGE_BUCKET") or _DOTENV.get("SUPABASE_STORAGE_BUCKET", "menu-uploads")
HOSTED_DATABASE_URL = os.getenv("HOSTED_DATABASE_URL") or _DOTENV.get("HOSTED_DATABASE_URL", "")

pytestmark = pytest.mark.skipif(
    not (RUN_CLOUD_TESTS and SUPABASE_URL and SUPABASE_ANON_KEY and SUPABASE_SERVICE_ROLE_KEY and HOSTED_DATABASE_URL),
    reason="Set RUN_CLOUD_TESTS=1 with SUPABASE_* and HOSTED_DATABASE_URL to run live cloud integration tests.",
)


def _admin_headers() -> dict[str, str]:
    return {
        "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}",
        "apikey": SUPABASE_SERVICE_ROLE_KEY,
        "Content-Type": "application/json",
    }


def _create_temp_user(email: str, password: str) -> str:
    base = SUPABASE_URL.rstrip("/")
    resp = httpx.post(
        f"{base}/auth/v1/admin/users",
        headers=_admin_headers(),
        json={"email": email, "password": password, "email_confirm": True},
        timeout=20.0,
    )
    assert resp.status_code in (200, 201), resp.text
    return resp.json()["id"]


def _delete_temp_user(user_id: str) -> None:
    base = SUPABASE_URL.rstrip("/")
    httpx.delete(
        f"{base}/auth/v1/admin/users/{user_id}",
        headers=_admin_headers(),
        timeout=20.0,
    )


def test_hosted_postgres_migrations_and_rls():
    """Verify hosted Supabase Postgres has Alembic head applied and RLS enabled on all public tables."""
    pg_url = HOSTED_DATABASE_URL.replace("postgresql+psycopg://", "postgresql://", 1)
    with psycopg.connect(pg_url, connect_timeout=15) as conn:
        ver = conn.execute("SELECT version_num FROM alembic_version").fetchone()
        assert ver is not None and ver[0] == "0002_phase2b_auth_and_jobs"

        rls_rows = conn.execute(
            """
            SELECT c.relname, c.relrowsecurity
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'public' AND c.relkind = 'r';
            """
        ).fetchall()
        assert len(rls_rows) >= 10
        for name, enabled in rls_rows:
            assert enabled is True, f"RLS is not enabled on {name}"


def test_live_supabase_auth_refresh_logout_and_jwks():
    """Verify live user login, JWKS verification, refresh_session, and sign_out."""
    base = SUPABASE_URL.rstrip("/")
    email = f"palate-auth-{uuid.uuid4().hex[:10]}@example.com"
    password = f"Palate!{uuid.uuid4().hex[:12]}"
    user_id = _create_temp_user(email, password)

    try:
        auth_client = SupabaseAuthClient(supabase_url=base, anon_key=SUPABASE_ANON_KEY)
        session_data = auth_client.sign_in_with_password(email=email, password=password)
        access_token = session_data.get("access_token")
        refresh_token = session_data.get("refresh_token")
        assert access_token and refresh_token

        validator = SupabaseJWKSValidator(supabase_url=base)
        claims = validator.verify(access_token)
        assert str(claims.user_id) == user_id
        assert claims.email == email

        refreshed = auth_client.refresh_session(refresh_token)
        new_access_token = refreshed.get("access_token")
        assert new_access_token
        refreshed_claims = validator.verify(new_access_token)
        assert str(refreshed_claims.user_id) == user_id

        auth_client.sign_out(new_access_token)

        # Refresh token must be rejected after logout
        from backend.app.auth.supabase_auth_client import AuthClientError
        with pytest.raises(AuthClientError):
            auth_client.refresh_session(refresh_token)
    finally:
        _delete_temp_user(user_id)


def test_live_supabase_private_storage_roundtrip():
    """Verify private bucket upload, download, signed URL, and unauthenticated public rejection."""
    storage = SupabaseObjectStorage(
        supabase_url=SUPABASE_URL,
        service_role_key=SUPABASE_SERVICE_ROLE_KEY,
        bucket=SUPABASE_STORAGE_BUCKET,
    )
    restaurant_id = uuid.uuid4()
    payload = b"Category,Name,Price\nTea,Masala Chai,40\n"

    stored = storage.upload_bytes(
        restaurant_id=restaurant_id,
        filename="smoke_menu.csv",
        content=payload,
        content_type="text/csv",
    )
    try:
        assert storage.download_bytes(restaurant_id, stored.storage_key) == payload

        signed_url = storage.create_signed_url(restaurant_id, stored.storage_key, expires_in_seconds=60)
        signed_resp = httpx.get(signed_url, timeout=15.0)
        assert signed_resp.status_code == 200
        assert signed_resp.content == payload

        public_attempt = httpx.get(
            f"{SUPABASE_URL.rstrip('/')}/storage/v1/object/public/{SUPABASE_STORAGE_BUCKET}/{stored.storage_key}",
            timeout=15.0,
        )
        assert public_attempt.status_code in (400, 401, 403, 404)
    finally:
        storage.delete_object(restaurant_id, stored.storage_key)


def test_live_end_to_end_onboarding_ingestion_isolation_and_public_menu():
    """End-to-end cloud test against hosted Postgres + live Auth/JWKS + private Supabase Storage."""
    base = SUPABASE_URL.rstrip("/")
    email_a = f"palate-owner-a-{uuid.uuid4().hex[:8]}@example.com"
    email_b = f"palate-owner-b-{uuid.uuid4().hex[:8]}@example.com"
    password = f"Palate!{uuid.uuid4().hex[:12]}"
    uid_a = _create_temp_user(email_a, password)
    uid_b = _create_temp_user(email_b, password)

    engine = create_db_engine(Settings(DATABASE_URL=HOSTED_DATABASE_URL))
    factory = create_session_factory(engine)
    storage = SupabaseObjectStorage(
        supabase_url=base,
        service_role_key=SUPABASE_SERVICE_ROLE_KEY,
        bucket=SUPABASE_STORAGE_BUCKET,
    )
    settings = Settings(
        DATABASE_URL=HOSTED_DATABASE_URL,
        PALATE_ENV="production",
        PALATE_ENABLE_DEV_AUTH=False,
        PALATE_STORAGE_BACKEND="supabase",
        SUPABASE_URL=base,
        SUPABASE_ANON_KEY=SUPABASE_ANON_KEY,
        SUPABASE_SERVICE_ROLE_KEY=SUPABASE_SERVICE_ROLE_KEY,
        SUPABASE_STORAGE_BUCKET=SUPABASE_STORAGE_BUCKET,
    )
    app = create_app(
        settings=settings,
        session_factory=factory,
        token_verifier=SupabaseJWKSValidator(supabase_url=base),
        object_storage=storage,
        auth_client=SupabaseAuthClient(supabase_url=base, anon_key=SUPABASE_ANON_KEY),
    )
    client = TestClient(app)

    created_restaurant_id: uuid.UUID | None = None
    uploaded_storage_key: str | None = None

    try:
        # Dev auth must be disabled in hosted/production mode
        assert client.get("/api/v1/auth/mode").json()["dev_auth_enabled"] is False
        assert client.post("/api/v1/auth/dev-login", json={"email": email_a}).status_code == 404

        auth_client = SupabaseAuthClient(supabase_url=base, anon_key=SUPABASE_ANON_KEY)
        tok_a = auth_client.sign_in_with_password(email=email_a, password=password)["access_token"]
        tok_b = auth_client.sign_in_with_password(email=email_b, password=password)["access_token"]
        headers_a = {"Authorization": f"Bearer {tok_a}"}
        headers_b = {"Authorization": f"Bearer {tok_b}"}

        slug = f"cloud-smoke-{uuid.uuid4().hex[:8]}"
        r_resp = client.post(
            "/api/v1/restaurants",
            headers=headers_a,
            json={"name": "Cloud Smoke Bistro", "slug": slug, "currency": "INR", "timezone": "Asia/Kolkata"},
        )
        assert r_resp.status_code == 201, r_resp.text
        created_restaurant_id = uuid.UUID(r_resp.json()["id"])

        # Tenant isolation: User B cannot view User A's restaurant
        assert client.get(f"/api/v1/restaurants/{created_restaurant_id}", headers=headers_b).status_code in (403, 404)

        # Direct Supabase PostgREST anonymous & authenticated cross-tenant access must be blocked by RLS
        anon_rest = httpx.get(
            f"{base}/rest/v1/restaurants?id=eq.{created_restaurant_id}",
            headers={"apikey": SUPABASE_ANON_KEY, "Authorization": f"Bearer {SUPABASE_ANON_KEY}"},
            timeout=15.0,
        )
        assert anon_rest.status_code in (401, 403) or anon_rest.json() == []

        auth_b_rest = httpx.get(
            f"{base}/rest/v1/restaurants?id=eq.{created_restaurant_id}",
            headers={"apikey": SUPABASE_ANON_KEY, "Authorization": f"Bearer {tok_b}"},
            timeout=15.0,
        )
        assert auth_b_rest.status_code in (401, 403) or auth_b_rest.json() == []

        m_resp = client.post(
            f"/api/v1/restaurants/{created_restaurant_id}/menus",
            headers=headers_a,
            json={"name": "Cloud Menu"},
        )
        assert m_resp.status_code == 201, m_resp.text
        menu_id = m_resp.json()["id"]

        csv_bytes = b"Category,Name,Price\nTea,Ginger Chai,45.00\n"
        up_resp = client.post(
            f"/api/v1/restaurants/{created_restaurant_id}/menus/{menu_id}/ingestion-jobs",
            headers={**headers_a, "Idempotency-Key": f"cloud-{uuid.uuid4().hex}"},
            files={"files": ("cloud_menu.csv", csv_bytes, "text/csv")},
            data={"mode": "create_new"},
        )
        assert up_resp.status_code == 202, up_resp.text
        job_id = uuid.UUID(up_resp.json()["id"])

        worker = IngestionJobWorker(storage=storage)
        with session_scope(factory) as s:
            processed = worker.run_once(s)
            assert processed is not None
            assert processed.id == job_id
            assert processed.status == "completed"
            if getattr(processed, "storage_refs", None):
                ref = processed.storage_refs[0]
                uploaded_storage_key = ref.get("storage_key") if isinstance(ref, dict) else ref

        draft = client.get(f"/api/v1/restaurants/{created_restaurant_id}/menus/{menu_id}/draft", headers=headers_a).json()
        approved = client.post(
            f"/api/v1/restaurants/{created_restaurant_id}/menus/{menu_id}/revisions/{draft['id']}/review",
            headers=headers_a,
            json={"allow_unresolved_ambiguities": True},
        )
        assert approved.status_code == 200, approved.text

        published = client.post(
            f"/api/v1/restaurants/{created_restaurant_id}/menus/{menu_id}/revisions/{approved.json()['id']}/publish",
            headers=headers_a,
        )
        assert published.status_code == 200, published.text

        pub_menu = client.get(f"/api/v1/public/restaurants/{slug}/menu")
        assert pub_menu.status_code == 200, pub_menu.text
        body = pub_menu.json()
        assert body["restaurant"]["name"] == "Cloud Smoke Bistro"
        assert body["categories"][0]["items"][0]["name"] == "Ginger Chai"
        assert Decimal(str(body["categories"][0]["items"][0]["base_price"])) == Decimal("45")
    finally:
        if created_restaurant_id and uploaded_storage_key:
            try:
                storage.delete_object(created_restaurant_id, uploaded_storage_key)
            except Exception:
                pass
        with session_scope(factory) as s:
            if created_restaurant_id:
                s.execute(text("DELETE FROM restaurants WHERE id = :rid"), {"rid": created_restaurant_id})
            for uid in (uid_a, uid_b):
                s.execute(text("DELETE FROM user_profiles WHERE id = :uid"), {"uid": uuid.UUID(uid)})
        engine.dispose()
        _delete_temp_user(uid_a)
        _delete_temp_user(uid_b)
