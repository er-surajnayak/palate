"""R3.2 & R3.4 integration tests: AI Menu Studio operation engine, multimodal ingest, isolation, and STT."""

from __future__ import annotations

from decimal import Decimal
import io
import os
import uuid
import wave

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
from backend.app.db.session import create_db_engine, create_session_factory
from backend.app.services.intelligence.provider import ProviderCallResult
from backend.app.services.speech import TranscriptionResult
from backend.app.services.studio.engine import StudioIntentOp, StudioOperationPlan
from backend.app.storage import LocalObjectStorage

_DOTENV = dotenv_values(".env") if os.path.exists(".env") else {}
TEST_DB_URL = os.getenv("TEST_DATABASE_URL") or _DOTENV.get("TEST_DATABASE_URL", "")
if TEST_DB_URL and "localhost" not in TEST_DB_URL and "127.0.0.1" not in TEST_DB_URL:
    if os.getenv("ALLOW_HOSTED_TEST_DB") != "1":
        raise RuntimeError("Refusing non-local test DB without ALLOW_HOSTED_TEST_DB=1.")

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL.startswith("postgresql"),
    reason="PostgreSQL TEST_DATABASE_URL not configured.",
)


class _TestVerifier:
    def __init__(self, public_key) -> None:
        self.public_key = public_key

    def verify(self, token: str) -> VerifiedTokenClaims:
        try:
            payload = jwt.decode(
                token,
                self.public_key,
                algorithms=["RS256"],
                audience="authenticated",
                issuer="https://test.supabase.co/auth/v1",
                options={"require": ["exp", "sub", "aud", "iss"]},
            )
        except jwt.InvalidTokenError as exc:
            raise AuthenticationError(str(exc)) from exc
        return VerifiedTokenClaims(
            user_id=uuid.UUID(payload["sub"]),
            email=payload.get("email"),
            role="authenticated",
            raw_claims=payload,
        )


def _mint(private_key, user_id: uuid.UUID, email: str) -> str:
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "sub": str(user_id),
            "email": email,
            "role": "authenticated",
            "aud": "authenticated",
            "iss": "https://test.supabase.co/auth/v1",
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(hours=1)).timestamp()),
        },
        private_key,
        algorithm="RS256",
    )


class _FakeStudioProvider:
    model_name = "fake-studio"
    embedding_model = "none"

    def generate_structured(self, *, prompt: str, schema, **kwargs) -> ProviderCallResult:
        low = prompt.split("Owner instruction:")[-1].lower()
        if "south indian breakfast" in low:
            plan = StudioOperationPlan(
                assistant_message="Prepared 2 South Indian breakfast items including Masala Dosa.",
                operations=[
                    StudioIntentOp(
                        action="create_item",
                        category_name="South Indian Breakfast",
                        item_name="Masala Dosa",
                        price=Decimal("90"),
                    ),
                    StudioIntentOp(
                        action="create_item",
                        category_name="South Indian Breakfast",
                        item_name="Breakfast Combo",
                        price=Decimal("140"),
                        combo_items=["Idli", "Vada", "Filter Coffee"],
                    ),
                ],
            )
        elif "increase all pizza prices by 10%" in low:
            plan = StudioOperationPlan(
                assistant_message="Increase all Pizza prices by 10%.",
                operations=[
                    StudioIntentOp(
                        action="bulk_price_adjust",
                        target_category="Pizza",
                        percent_delta=Decimal("10"),
                    )
                ],
            )
        elif "unavailable" in low:
            plan = StudioOperationPlan(
                assistant_message="Mark chicken dishes unavailable.",
                operations=[
                    StudioIntentOp(
                        action="change_availability",
                        name_filter="chicken",
                    )
                ],
            )
        elif "ambiguous" in low:
            plan = StudioOperationPlan(
                assistant_message="Please specify which dish price to update.",
                clarification_needed=True,
                clarification_question="Which dish price would you like to change and to what amount?",
            )
        else:
            plan = StudioOperationPlan(
                assistant_message="Add Margherita Pizza for ₹200.",
                operations=[
                    StudioIntentOp(
                        action="create_item",
                        category_name="Pizza",
                        item_name="Margherita Pizza",
                        price=Decimal("200"),
                    ),
                    StudioIntentOp(
                        action="create_item",
                        category_name="Starters",
                        item_name="Chicken Tikka",
                        price=Decimal("220"),
                    ),
                ],
            )
        return ProviderCallResult(parsed=plan, input_tokens=50, output_tokens=50, latency_ms=10.0, cache_hit=False, attempts=1)

    def embed_texts(self, texts: list[str]):
        raise NotImplementedError


class _FakeSttProvider:
    model_name = "whisper-large-v3-turbo"

    def transcribe(self, *, audio_bytes: bytes, filename: str, content_type: str, language=None, prompt=None):
        return TranscriptionResult(
            text="Add Masala Dosa for ₹90",
            language=language or "en",
            model=self.model_name,
            latency_ms=42.5,
        )


def _make_wav_bytes() -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\x00\x00" * 1600)
    return buf.getvalue()


@pytest.fixture(scope="module")
def r3_env(tmp_path_factory):
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", TEST_DB_URL)
    command.upgrade(cfg, "head")

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    verifier = _TestVerifier(private_key.public_key())
    storage = LocalObjectStorage(root_dir=tmp_path_factory.mktemp("r3_storage"))
    settings = Settings(database_url=TEST_DB_URL, palate_env="local", palate_enable_dev_auth=False)
    engine = create_db_engine(settings)
    session_factory = create_session_factory(engine)
    app = create_app(
        settings=settings,
        token_verifier=verifier,
        object_storage=storage,
        session_factory=session_factory,
        intelligence_provider=_FakeStudioProvider(),
    )
    app.state.stt_provider = _FakeSttProvider()
    with TestClient(app) as client:
        yield client, private_key, storage
    engine.dispose()


def test_studio_operations_preview_approve_reject_and_isolation(r3_env):
    client, key, _ = r3_env
    owner_a = uuid.uuid4()
    owner_b = uuid.uuid4()
    hdr_a = {"Authorization": f"Bearer {_mint(key, owner_a, f'st-a-{owner_a.hex[:6]}@example.com')}"}
    hdr_b = {"Authorization": f"Bearer {_mint(key, owner_b, f'st-b-{owner_b.hex[:6]}@example.com')}"}

    # Upgrade Owner A from Starter to Professional (includes AI Menu Studio & voice dictation).
    sub_a = client.get("/api/v1/subscription", headers=hdr_a).json()
    upg_a = client.patch(
        "/api/v1/subscription/plan",
        headers=hdr_a,
        json={"plan_code": "professional", "expected_version": sub_a["version"]},
    )
    assert upg_a.status_code == 200

    rest = client.post(
        "/api/v1/restaurants",
        headers=hdr_a,
        json={"name": "Studio Kitchen", "slug": f"studio-{uuid.uuid4().hex[:6]}", "currency": "INR"},
    ).json()
    rest_id = rest["id"]

    # Create studio session
    sess = client.post(f"/api/v1/restaurants/{rest_id}/studio/sessions", headers=hdr_a, json={}).json()
    sess_id = sess["id"]

    # Cross-tenant isolation check
    assert client.get(f"/api/v1/restaurants/{rest_id}/studio/sessions/{sess_id}", headers=hdr_b).status_code == 403

    # 1) Create South Indian breakfast menu + combo -> preview -> reject leaves empty
    m1 = client.post(
        f"/api/v1/restaurants/{rest_id}/studio/sessions/{sess_id}/messages",
        headers=hdr_a,
        json={"message": "Create a South Indian breakfast menu"},
    )
    assert m1.status_code == 200
    prop1 = m1.json()["pending_proposal"]
    assert prop1 is not None and len(prop1["diffs"]) == 2

    rej = client.post(
        f"/api/v1/restaurants/{rest_id}/studio/sessions/{sess_id}/proposals/{prop1['proposal_id']}/reject",
        headers=hdr_a,
    )
    assert rej.status_code == 200 and rej.json()["pending_proposal"] is None
    assert client.get(f"/api/v1/restaurants/{rest_id}/menus", headers=hdr_a).json() == []

    # 2) Seed Pizza & Chicken items -> apply -> then test 10% bulk price increase
    m2 = client.post(
        f"/api/v1/restaurants/{rest_id}/studio/sessions/{sess_id}/messages",
        headers=hdr_a,
        json={"message": "Add Margherita Pizza and Chicken Tikka"},
    ).json()
    prop2 = m2["pending_proposal"]
    app2 = client.post(
        f"/api/v1/restaurants/{rest_id}/studio/sessions/{sess_id}/proposals/{prop2['proposal_id']}/apply",
        headers=hdr_a,
    )
    assert app2.status_code == 200
    menu_id = app2.json()["menu_id"]

    m3 = client.post(
        f"/api/v1/restaurants/{rest_id}/studio/sessions/{sess_id}/messages",
        headers=hdr_a,
        json={"message": "Increase all pizza prices by 10%"},
    ).json()
    prop3 = m3["pending_proposal"]
    assert prop3["diffs"][0]["before"]["base_price"] == "200.00"
    assert prop3["diffs"][0]["after"]["base_price"] == "220.00"

    app3 = client.post(
        f"/api/v1/restaurants/{rest_id}/studio/sessions/{sess_id}/proposals/{prop3['proposal_id']}/apply",
        headers=hdr_a,
    )
    assert app3.status_code == 200 and app3.json()["new_revision_number"] == 2

    # 3) Clarification request leaves pending_proposal null
    m4 = client.post(
        f"/api/v1/restaurants/{rest_id}/studio/sessions/{sess_id}/messages",
        headers=hdr_a,
        json={"message": "ambiguous price edit"},
    ).json()
    assert m4["pending_proposal"] is None
    assert "Which dish" in m4["messages"][-1]["text"]

    # 4) Multimodal CSV ingest inside studio
    csv_bytes = b"Category,Item,Price,Dietary\nDesserts,Gulab Jamun,80,veg\n"
    ing = client.post(
        f"/api/v1/restaurants/{rest_id}/studio/sessions/{sess_id}/ingest",
        headers=hdr_a,
        data={"mode": "merge_update", "instruction": "Add these desserts"},
        files={"files": ("desserts.csv", csv_bytes, "text/csv")},
    )
    assert ing.status_code == 200
    assert ing.json()["job_status"] == "completed"
    assert ing.json()["items_extracted"] == 1
    assert menu_id is not None


def test_voice_dictation_stt_endpoint_privacy_and_validation(r3_env):
    client, key, storage = r3_env
    owner = uuid.uuid4()
    hdr = {"Authorization": f"Bearer {_mint(key, owner, f'stt-{owner.hex[:6]}@example.com')}"}

    # Unauthenticated rejected
    assert client.post("/api/v1/audio/transcribe", files={"file": ("a.wav", _make_wav_bytes(), "audio/wav")}).status_code == 401

    # Upgrade owner from Starter to Professional (includes AI Menu Studio & voice dictation).
    sub = client.get("/api/v1/subscription", headers=hdr).json()
    upg = client.patch(
        "/api/v1/subscription/plan",
        headers=hdr,
        json={"plan_code": "professional", "expected_version": sub["version"]},
    )
    assert upg.status_code == 200

    # Unsupported extension rejected
    assert client.post("/api/v1/audio/transcribe", headers=hdr, files={"file": ("bad.txt", b"hello", "text/plain")}).status_code == 400

    # Valid transcription succeeds and stores nothing on disk
    before_files = list(storage.root_dir.rglob("*"))
    resp = client.post(
        "/api/v1/audio/transcribe",
        headers=hdr,
        data={"language": "en"},
        files={"file": ("dictation.wav", _make_wav_bytes(), "audio/wav")},
    )
    assert resp.status_code == 200
    assert resp.json()["text"] == "Add Masala Dosa for ₹90"
    assert list(storage.root_dir.rglob("*")) == before_files
