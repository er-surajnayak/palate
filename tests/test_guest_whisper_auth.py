"""Guest Whisper auth contract: conversation/order session auth, table scope,
rate limiting, and upload validation with a mocked Whisper provider.

Duplicate-check: owner Whisper (``/audio/transcribe``) and guest browser
SpeechRecognition already existed; this covers only the missing guest
backend auth contract (``/public/restaurants/{slug}/audio/transcribe``).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
from types import SimpleNamespace
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.api.main import create_app
from backend.app.api.rate_limit import SlidingWindowRateLimiter
from backend.app.auth.dependencies import get_db_session
from backend.app.auth.dev_auth import DevAuthManager
from backend.app.auth.password_auth import ChefAuthManager, CompositeTokenVerifier
from backend.app.core.config import Settings
from backend.app.db.models import Base, ConversationSession, Menu, Order, UserProfile
from backend.app.services.speech.stt_provider import (
    SpeechProviderUnavailableError,
    TranscriptionResult,
)


@compiles(PG_UUID, "sqlite")
def _compile_uuid_sqlite(_element, _compiler, **_kw):
    return "CHAR(36)"


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(_element, _compiler, **_kw):
    return "JSON"


class _FakeWhisper:
    model_name = "whisper-large-v3-turbo"

    def __init__(self, text: str = "Add one masala dosa", error: Exception | None = None):
        self._text = text
        self._error = error
        self.calls: list[dict] = []

    def transcribe(self, *, audio_bytes, filename, content_type, language=None, prompt=None):
        self.calls.append(
            {"size": len(audio_bytes), "filename": filename, "language": language, "prompt": prompt}
        )
        if self._error is not None:
            raise self._error
        return TranscriptionResult(
            text=self._text, language=language or "en", model=self.model_name, latency_ms=31.0
        )


def _now() -> datetime:
    return datetime.now(timezone.utc)


@pytest.fixture()
def guest_env():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    dev_auth = DevAuthManager()
    chef_auth = ChefAuthManager(secret="x" * 40)
    app = create_app(
        settings=Settings(
            _env_file=None,
            PALATE_ENV="local",
            PALATE_ENABLE_DEV_AUTH=True,
            PALATE_CHEF_JWT_SECRET="x" * 40,
            PALATE_RATE_LIMIT_GUEST_STT_PER_MIN=100,
        ),
        token_verifier=CompositeTokenVerifier(primary=dev_auth, chef_verifier=chef_auth),
        session_factory=SessionLocal,
    )
    provider = _FakeWhisper()
    app.state.stt_provider = provider

    def _override_db():
        s = SessionLocal()
        try:
            yield s
            s.commit()
        except Exception:
            s.rollback()
            raise
        finally:
            s.close()

    app.dependency_overrides[get_db_session] = _override_db

    with TestClient(app) as client:
        def make_restaurant(slug: str) -> uuid.UUID:
            # Fresh owner per restaurant: Starter trial allows one restaurant.
            uid = uuid.uuid4()
            email = f"owner-{slug}@guest.test"
            with SessionLocal() as s:
                s.add(UserProfile(id=uid, email=email, full_name="Owner", is_active=True))
                s.commit()
            owner_hdr = {
                "Authorization": f"Bearer {dev_auth.issue_token(user_id=uid, email=email)['access_token']}"
            }
            resp = client.post(
                "/api/v1/restaurants",
                headers=owner_hdr,
                json={"name": slug, "slug": slug, "currency": "INR"},
            )
            assert resp.status_code == 201, resp.text
            rid = uuid.UUID(resp.json()["id"])
            with SessionLocal() as s:
                s.add(Menu(id=uuid.uuid4(), restaurant_id=rid, name="Main", status="active"))
                s.commit()
            return rid

        def menu_id(rid: uuid.UUID) -> uuid.UUID:
            with SessionLocal() as s:
                return s.query(Menu).filter(Menu.restaurant_id == rid).one().id

        def make_conversation(rid, *, table="Table 5", expired=False, status="active") -> str:
            token = f"conv-{uuid.uuid4().hex}"
            with SessionLocal() as s:
                s.add(
                    ConversationSession(
                        id=uuid.uuid4(),
                        session_token=token,
                        restaurant_id=rid,
                        menu_id=menu_id(rid),
                        table_number=table,
                        messages=[],
                        preferences={},
                        last_recommendations=[],
                        status=status,
                        expires_at=_now() - timedelta(hours=1) if expired else _now() + timedelta(hours=2),
                    )
                )
                s.commit()
            return token

        def make_order(rid, *, table="Table 5", expired=False, closed=False) -> str:
            raw = f"order-{uuid.uuid4().hex}"
            with SessionLocal() as s:
                s.add(
                    Order(
                        id=uuid.uuid4(),
                        restaurant_id=rid,
                        table_number=table,
                        table_key=table.strip().lower(),
                        order_number=f"#{uuid.uuid4().hex[:6]}",
                        status="closed" if closed else "placed",
                        closed_at=_now() if closed else None,
                        customer_session_token_hash=hashlib.sha256(raw.encode()).hexdigest(),
                        customer_session_expires_at=(
                            _now() - timedelta(hours=1) if expired else _now() + timedelta(hours=2)
                        ),
                    )
                )
                s.commit()
            return raw

        yield SimpleNamespace(
            client=client,
            app=app,
            provider=provider,
            make_restaurant=make_restaurant,
            make_conversation=make_conversation,
            make_order=make_order,
        )
    engine.dispose()


def _post(env, slug, *, headers=None, data=None, filename="voice.webm", content=b"fake-audio", mime="audio/webm"):
    return env.client.post(
        f"/api/v1/public/restaurants/{slug}/audio/transcribe",
        headers=headers or {},
        data=data or {},
        files={"file": (filename, content, mime)},
    )


def test_guest_transcribe_requires_a_session(guest_env):
    guest_env.make_restaurant("guest-a")
    resp = _post(guest_env, "guest-a")
    assert resp.status_code == 401, resp.text
    assert guest_env.provider.calls == []


def test_guest_transcribe_with_conversation_session(guest_env):
    rid = guest_env.make_restaurant("guest-b")
    token = guest_env.make_conversation(rid)
    resp = _post(
        guest_env,
        "guest-b",
        headers={"X-Palate-Session-Token": token},
        data={"table_number": "Table 5", "language": "en"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["text"] == "Add one masala dosa"
    assert body["model"] == "whisper-large-v3-turbo"
    assert resp.headers["cache-control"] == "no-store"
    assert len(guest_env.provider.calls) == 1
    assert guest_env.provider.calls[0]["prompt"]  # vocab hint for English


def test_guest_transcribe_rejects_bad_expired_and_cross_restaurant_sessions(guest_env):
    rid = guest_env.make_restaurant("guest-c")
    other = guest_env.make_restaurant("guest-c2")
    expired = guest_env.make_conversation(rid, expired=True)
    foreign = guest_env.make_conversation(other)

    for token in ("not-a-session", expired, foreign):
        resp = _post(guest_env, "guest-c", headers={"X-Palate-Session-Token": token})
        assert resp.status_code == 401, (token, resp.text)
    assert guest_env.provider.calls == []


def test_guest_transcribe_table_mismatch_is_forbidden(guest_env):
    rid = guest_env.make_restaurant("guest-d")
    token = guest_env.make_conversation(rid, table="Table 5")
    resp = _post(
        guest_env,
        "guest-d",
        headers={"X-Palate-Session-Token": token},
        data={"table_number": "Table 9"},
    )
    assert resp.status_code == 403, resp.text
    assert guest_env.provider.calls == []


def test_guest_transcribe_with_order_session_and_table_scope(guest_env):
    rid = guest_env.make_restaurant("guest-e")
    order_token = guest_env.make_order(rid, table="Table 5")

    ok = _post(
        guest_env,
        "guest-e",
        headers={"X-Palate-Order-Session": order_token},
        data={"table_number": "table  5"},  # normalized like orders
    )
    assert ok.status_code == 200, ok.text

    mismatch = _post(
        guest_env,
        "guest-e",
        headers={"X-Palate-Order-Session": order_token},
        data={"table_number": "Table 9"},
    )
    assert mismatch.status_code == 403, mismatch.text
    assert len(guest_env.provider.calls) == 1


def test_guest_transcribe_rejects_expired_and_closed_order_sessions(guest_env):
    rid = guest_env.make_restaurant("guest-f")
    for token in (
        guest_env.make_order(rid, expired=True),
        guest_env.make_order(rid, closed=True),
        "not-an-order-session",
    ):
        resp = _post(guest_env, "guest-f", headers={"X-Palate-Order-Session": token})
        assert resp.status_code == 401, resp.text
    assert guest_env.provider.calls == []


def test_guest_transcribe_both_tokens_must_validate(guest_env):
    rid = guest_env.make_restaurant("guest-g")
    conv = guest_env.make_conversation(rid)
    resp = _post(
        guest_env,
        "guest-g",
        headers={"X-Palate-Session-Token": conv, "X-Palate-Order-Session": "bogus"},
    )
    assert resp.status_code == 401, resp.text
    assert guest_env.provider.calls == []


def test_guest_transcribe_unknown_restaurant_is_404(guest_env):
    resp = _post(guest_env, "no-such-place", headers={"X-Palate-Session-Token": "whatever"})
    assert resp.status_code == 404, resp.text
    assert guest_env.provider.calls == []


def test_guest_transcribe_upload_validation(guest_env):
    rid = guest_env.make_restaurant("guest-h")
    hdr = {"X-Palate-Session-Token": guest_env.make_conversation(rid)}

    assert _post(guest_env, "guest-h", headers=hdr, filename="voice.txt").status_code == 400
    assert _post(guest_env, "guest-h", headers=hdr, mime="text/plain").status_code == 400
    assert _post(guest_env, "guest-h", headers=hdr, content=b"").status_code == 400
    assert _post(guest_env, "guest-h", headers=hdr, content=b"x" * (5 * 1024 * 1024 + 1)).status_code == 413
    bad_lang = _post(guest_env, "guest-h", headers=hdr, data={"language": "en; DROP"})
    assert bad_lang.status_code == 400, bad_lang.text
    assert guest_env.provider.calls == []

    hindi = _post(guest_env, "guest-h", headers=hdr, data={"language": "hi"})
    assert hindi.status_code == 200, hindi.text
    assert guest_env.provider.calls[0]["prompt"] is None  # no English vocab hint


def test_guest_transcribe_rate_limited_per_session(guest_env):
    rid = guest_env.make_restaurant("guest-i")
    hdr = {"X-Palate-Session-Token": guest_env.make_conversation(rid)}
    guest_env.app.state.guest_stt_rate_limiter = SlidingWindowRateLimiter(
        max_requests=2, window_seconds=60
    )
    assert _post(guest_env, "guest-i", headers=hdr).status_code == 200
    assert _post(guest_env, "guest-i", headers=hdr).status_code == 200
    limited = _post(guest_env, "guest-i", headers=hdr)
    assert limited.status_code == 429, limited.text
    assert len(guest_env.provider.calls) == 2


def test_guest_transcribe_provider_unavailable_maps_to_503(guest_env):
    rid = guest_env.make_restaurant("guest-j")
    hdr = {"X-Palate-Session-Token": guest_env.make_conversation(rid)}
    guest_env.app.state.stt_provider = _FakeWhisper(
        error=SpeechProviderUnavailableError("Voice transcription service unreachable.")
    )
    resp = _post(guest_env, "guest-j", headers=hdr)
    assert resp.status_code == 503, resp.text


def test_guest_transcribe_path_in_openapi(guest_env):
    paths = guest_env.client.get("/openapi.json").json()["paths"]
    assert "/api/v1/public/restaurants/{slug}/audio/transcribe" in paths
    assert "/api/v1/audio/transcribe" in paths  # owner contract untouched
