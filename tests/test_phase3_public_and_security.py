"""Phase 3 public menu metadata, menu_id routing, and Supabase project identity guard tests."""

from __future__ import annotations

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
from backend.app.auth.jwt_verifier import VerifiedTokenClaims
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


def test_settings_rejects_mismatched_supabase_project_identity():
    """Settings must reject mismatched SUPABASE_PROJECT_REF, SUPABASE_URL, and Supabase DATABASE_URL."""
    with pytest.raises(ValueError, match="does not match"):
        Settings(
            SUPABASE_PROJECT_REF="projalpha",
            SUPABASE_URL="https://projbeta.supabase.co",
        )

    with pytest.raises(ValueError, match="does not match"):
        Settings(
            SUPABASE_PROJECT_REF="projalpha",
            SUPABASE_URL="https://projalpha.supabase.co",
            DATABASE_URL="postgresql+psycopg://postgres.projbeta:pw@aws-1-ap-south-1.pooler.supabase.com:5432/postgres",
        )

    valid = Settings(
        SUPABASE_PROJECT_REF="projalpha",
        SUPABASE_URL="https://projalpha.supabase.co",
        DATABASE_URL="postgresql+psycopg://postgres.projalpha:pw@aws-1-ap-south-1.pooler.supabase.com:5432/postgres",
    )
    assert valid.supabase_project_ref == "projalpha"


class _TestVerifier:
    def __init__(self, pub) -> None:
        self.pub = pub

    def verify(self, token: str) -> VerifiedTokenClaims:
        payload = jwt.decode(
            token,
            self.pub,
            algorithms=["RS256"],
            audience="authenticated",
            issuer="https://test.supabase.co/auth/v1",
        )
        return VerifiedTokenClaims(user_id=uuid.UUID(payload["sub"]), email=payload.get("email"), role=payload.get("role"), raw_claims=payload)


@pytest.mark.skipif(not TEST_DB_URL.startswith("postgresql"), reason="TEST_DATABASE_URL not configured.")
def test_public_menu_revision_timestamp_and_menu_id_selection(tmp_path):
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", TEST_DB_URL)
    command.upgrade(cfg, "head")
    engine = create_db_engine(Settings(DATABASE_URL=TEST_DB_URL))
    factory = create_session_factory(engine)

    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    storage = LocalObjectStorage(tmp_path / "storage")
    app = create_app(
        settings=Settings(DATABASE_URL=TEST_DB_URL, SUPABASE_PROJECT_REF="", LOCAL_STORAGE_DIR=str(tmp_path / "storage")),
        session_factory=factory,
        token_verifier=_TestVerifier(priv.public_key()),
        object_storage=storage,
    )
    client = TestClient(app)

    uid = uuid.uuid4()
    now = int(time.time())
    tok = jwt.encode(
        {"sub": str(uid), "email": f"p3-{uid.hex[:8]}@example.com", "aud": "authenticated", "iss": "https://test.supabase.co/auth/v1", "iat": now, "exp": now + 3600},
        priv,
        algorithm="RS256",
    )
    headers = {"Authorization": f"Bearer {tok}"}

    try:
        slug = f"p3-pub-{uuid.uuid4().hex[:8]}"
        rid = client.post("/api/v1/restaurants", headers=headers, json={"name": "P3 Bistro", "slug": slug, "currency": "INR", "timezone": "Asia/Kolkata"}).json()["id"]

        menu_ids = []
        for idx, (mname, item_name) in enumerate([("Lunch", "Dal Fry"), ("Dinner", "Paneer Butter Masala")]):
            mid = client.post(f"/api/v1/restaurants/{rid}/menus", headers=headers, json={"name": mname}).json()["id"]
            menu_ids.append(mid)
            up = client.post(
                f"/api/v1/restaurants/{rid}/menus/{mid}/ingestion-jobs",
                headers={**headers, "Idempotency-Key": f"p3-{idx}-{uuid.uuid4().hex}"},
                files={"files": ("menu.csv", f"Category,Name,Price\nMains,{item_name},180.00\n".encode(), "text/csv")},
                data={"mode": "create_new"},
            )
            assert up.status_code == 202
            worker = IngestionJobWorker(storage=storage)
            with session_scope(factory) as s:
                assert worker.run_once(s).status == "completed"
            draft = client.get(f"/api/v1/restaurants/{rid}/menus/{mid}/draft", headers=headers).json()
            app_rev = client.post(
                f"/api/v1/restaurants/{rid}/menus/{mid}/revisions/{draft['id']}/review",
                headers=headers,
                json={"allow_unresolved_ambiguities": True},
            ).json()
            pub = client.post(f"/api/v1/restaurants/{rid}/menus/{mid}/revisions/{app_rev['id']}/publish", headers=headers)
            assert pub.status_code == 200

        # Selecting second menu explicitly via ?menu_id=
        res2 = client.get(f"/api/v1/public/restaurants/{slug}/menu?menu_id={menu_ids[1]}")
        assert res2.status_code == 200
        body2 = res2.json()
        assert body2["menu_name"] == "Dinner"
        assert body2["revision_number"] >= 2
        assert body2["published_at"] is not None
        assert body2["categories"][0]["items"][0]["name"] == "Paneer Butter Masala"
    finally:
        engine.dispose()
