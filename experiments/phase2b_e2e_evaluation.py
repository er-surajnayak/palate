"""Phase 2B end-to-end backend evaluation using the 273-item Cafe Stories dataset."""

from __future__ import annotations

from decimal import Decimal
import json
from pathlib import Path
import time
import uuid

from alembic import command
from alembic.config import Config
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
import jwt

from backend.app.api.main import create_app
from backend.app.auth.jwt_verifier import VerifiedTokenClaims
from backend.app.core.config import get_settings
from backend.app.db.session import create_db_engine, create_session_factory, session_scope
from backend.app.storage import LocalObjectStorage
from backend.app.workers.ingestion_worker import IngestionJobWorker


class _EvalVerifier:
    def __init__(self, pub) -> None:
        self.pub = pub

    def verify(self, token: str) -> VerifiedTokenClaims:
        payload = jwt.decode(
            token,
            self.pub,
            algorithms=["RS256"],
            audience="authenticated",
            issuer="https://eval.supabase.co/auth/v1",
        )
        return VerifiedTokenClaims(
            user_id=uuid.UUID(payload["sub"]),
            email=payload.get("email"),
            role=payload.get("role"),
            raw_claims=payload,
        )


def run_e2e_evaluation() -> dict:
    settings = get_settings()
    if not settings.database_url:
        raise RuntimeError("DATABASE_URL is not configured.")

    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", settings.database_url)
    command.upgrade(cfg, "head")

    engine = create_db_engine(settings)
    factory = create_session_factory(engine)
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub = priv.public_key()
    storage = LocalObjectStorage(root_dir=Path(".storage/eval_uploads"), max_size_mb=20)
    app = create_app(
        settings=settings,
        token_verifier=_EvalVerifier(pub),
        object_storage=storage,
        session_factory=factory,
    )
    client = TestClient(app)
    worker = IngestionJobWorker(storage=storage, extractor=None)

    owner_id = uuid.uuid4()
    outsider_id = uuid.uuid4()
    now = int(time.time())
    owner_tok = jwt.encode(
        {"sub": str(owner_id), "email": f"eval_owner_{owner_id.hex[:6]}@palate.local", "aud": "authenticated", "iss": "https://eval.supabase.co/auth/v1", "exp": now + 3600},
        priv,
        algorithm="RS256",
    )
    outsider_tok = jwt.encode(
        {"sub": str(outsider_id), "email": f"outsider_{outsider_id.hex[:6]}@palate.local", "aud": "authenticated", "iss": "https://eval.supabase.co/auth/v1", "exp": now + 3600},
        priv,
        algorithm="RS256",
    )

    slug = f"cafe-stories-e2e-{uuid.uuid4().hex[:6]}"
    r_id = client.post(
        "/api/v1/restaurants",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"name": "Cafe Stories (E2E Eval)", "slug": slug, "currency": "INR"},
    ).json()["id"]
    m_id = client.post(
        f"/api/v1/restaurants/{r_id}/menus",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"name": "Main Menu"},
    ).json()["id"]

    raw_menu_bytes = Path("datasets/processed/cafe-stories/menu.json").read_bytes()
    job_id = client.post(
        f"/api/v1/restaurants/{r_id}/menus/{m_id}/ingestion-jobs",
        headers={"Authorization": f"Bearer {owner_tok}"},
        files={"files": ("menu.json", raw_menu_bytes, "application/json")},
        data={"mode": "create_new"},
    ).json()["id"]

    with session_scope(factory) as s:
        worker.run_once(s)

    draft = client.get(
        f"/api/v1/restaurants/{r_id}/menus/{m_id}/draft",
        headers={"Authorization": f"Bearer {owner_tok}"},
    ).json()
    rev1_id = draft["id"]
    rev2 = client.post(
        f"/api/v1/restaurants/{r_id}/menus/{m_id}/revisions/{rev1_id}/review",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"allow_unresolved_ambiguities": True},
    ).json()
    client.post(
        f"/api/v1/restaurants/{r_id}/menus/{m_id}/revisions/{rev2['id']}/publish",
        headers={"Authorization": f"Bearer {owner_tok}"},
    )

    pub_initial = client.get(f"/api/v1/public/restaurants/{slug}/menu/items?q=Chicken+Burger").json()
    cb_initial = next(i for i in pub_initial if i["item_id"] == "item_chicken_burger")

    # Update Chicken Burger 110 -> 120 (draft rev 3)
    rev3 = client.post(
        f"/api/v1/restaurants/{r_id}/menus/{m_id}/operations",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={
            "expected_revision_number": 2,
            "operations": [{"op_type": "update_price", "item_id": "item_chicken_burger", "new_price": "120"}],
        },
    ).json()
    pub_before_publish = client.get(f"/api/v1/public/restaurants/{slug}/menu/items?q=Chicken+Burger").json()
    cb_before = next(i for i in pub_before_publish if i["item_id"] == "item_chicken_burger")

    rev4 = client.post(
        f"/api/v1/restaurants/{r_id}/menus/{m_id}/revisions/{rev3['id']}/review",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"allow_unresolved_ambiguities": True},
    ).json()
    client.post(
        f"/api/v1/restaurants/{r_id}/menus/{m_id}/revisions/{rev4['id']}/publish",
        headers={"Authorization": f"Bearer {owner_tok}"},
    )
    pub_after_publish = client.get(f"/api/v1/public/restaurants/{slug}/menu/items?q=Chicken+Burger").json()
    cb_after = next(i for i in pub_after_publish if i["item_id"] == "item_chicken_burger")

    all_draft_items = [
        i
        for c in draft["snapshot"]["categories"]
        for i in (c["items"] + [si for sub in c.get("subcategories", []) for si in sub["items"]])
    ]
    gobi_id = next(i["item_id"] for i in all_draft_items if i["original_name"] == "Gobi Manchurian")

    # Mark Gobi Manchurian unavailable & publish
    rev5 = client.post(
        f"/api/v1/restaurants/{r_id}/menus/{m_id}/operations",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={
            "expected_revision_number": 4,
            "operations": [{"op_type": "change_availability", "item_id": gobi_id, "availability": "unavailable"}],
        },
    ).json()
    rev6 = client.post(
        f"/api/v1/restaurants/{r_id}/menus/{m_id}/revisions/{rev5['id']}/review",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"allow_unresolved_ambiguities": True},
    ).json()
    client.post(
        f"/api/v1/restaurants/{r_id}/menus/{m_id}/revisions/{rev6['id']}/publish",
        headers={"Authorization": f"Bearer {owner_tok}"},
    )
    gobi_pub = client.get(f"/api/v1/public/restaurants/{slug}/menu/items?q=Gobi+Manchurian").json()
    gobi_item = next(i for i in gobi_pub if i["item_id"] == gobi_id)

    # Rollback to rev2
    client.post(
        f"/api/v1/restaurants/{r_id}/menus/{m_id}/rollback",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"target_revision_id": rev2["id"], "publish": True},
    )
    pub_after_rollback = client.get(f"/api/v1/public/restaurants/{slug}/menu/items?q=Chicken+Burger").json()
    cb_rollback = next(i for i in pub_after_rollback if i["item_id"] == "item_chicken_burger")

    # Unauthorized cross-tenant check
    unauth_status = client.get(
        f"/api/v1/restaurants/{r_id}",
        headers={"Authorization": f"Bearer {outsider_tok}"},
    ).status_code

    engine.dispose()
    report = {
        "job_id": job_id,
        "initial_public_chicken_burger_price": str(cb_initial["base_price"]),
        "before_publish_chicken_burger_price": str(cb_before["base_price"]),
        "after_publish_chicken_burger_price": str(cb_after["base_price"]),
        "gobi_availability_after_publish": gobi_item["availability"],
        "after_rollback_chicken_burger_price": str(cb_rollback["base_price"]),
        "unauthorized_access_status": unauth_status,
    }
    Path("datasets/processed/cafe-stories/phase2b_evaluation_report.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    return report


if __name__ == "__main__":
    print(json.dumps(run_e2e_evaluation(), indent=2))
