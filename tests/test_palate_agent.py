"""Palate AI Agent v1: credit tiers, grounded chat, confirm-before-execute, chef gate."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.api.main import create_app
from backend.app.auth.dependencies import get_db_session
from backend.app.auth.dev_auth import DevAuthManager
from backend.app.auth.password_auth import ChefAuthManager, CompositeTokenVerifier
from backend.app.core.config import Settings
from backend.app.db.models import (
    AiInteractionEvent,
    Base,
    Menu,
    MenuRevision,
    RestaurantMembership,
    UserProfile,
)
from backend.app.schemas.menu import (
    AvailabilityStatus,
    DietaryType,
    MenuCategory,
    MenuItem,
    RestaurantMenu,
    SourceReference,
)
from backend.app.services.agent import AgentAnswer, AgentSuggestedAction
from backend.app.services.intelligence.provider import ProviderCallResult, ProviderUnavailableError
from backend.app.services.subscriptions.config import PlanCode, load_entitlement_config


@compiles(PG_UUID, "sqlite")
def _compile_uuid_sqlite(_element, _compiler, **_kw):
    return "CHAR(36)"


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(_element, _compiler, **_kw):
    return "JSON"


class _FakeAgentProvider:
    model_name = "fake-agent-model"
    embedding_model = "fake-embed"

    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.prompts: list[str] = []

    def generate_structured(self, *, system_instruction, prompt, schema, cache_namespace, max_output_tokens=1024):
        self.prompts.append(prompt)
        if self.fail:
            raise ProviderUnavailableError("fake outage")
        return ProviderCallResult(
            parsed=AgentAnswer(
                answer="Push Masala Dosa tonight; it is available and priced at 120.",
                suggested_actions=[
                    AgentSuggestedAction(
                        type="mark_sold_out", label="", item_id="dosa_1", item_name="Masala Dosa"
                    ),
                    AgentSuggestedAction(
                        type="mark_sold_out", label="Bogus", item_id="not_real", item_name="Ghost"
                    ),
                ],
            ),
            input_tokens=120,
            output_tokens=40,
            latency_ms=12.0,
            cache_hit=False,
            attempts=1,
        )

    def embed_texts(self, texts):
        return [[0.0] for _ in texts], 1.0


@pytest.fixture()
def agent_env():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    dev_auth = DevAuthManager()
    chef_auth = ChefAuthManager(secret="test-only-chef-secret-for-agent-tests")
    verifier = CompositeTokenVerifier(primary=dev_auth, chef_verifier=chef_auth)
    app = create_app(
        settings=Settings(
            _env_file=None,
            PALATE_ENV="local",
            PALATE_ENABLE_DEV_AUTH=True,
            PALATE_CHEF_JWT_SECRET="test-only-chef-secret-for-agent-tests",
        ),
        token_verifier=verifier,
        session_factory=SessionLocal,
    )
    provider = _FakeAgentProvider()
    app.state.intelligence_provider = provider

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

    def _hdr(email: str, *, role: str = "standard"):
        uid = uuid.uuid4()
        with SessionLocal() as s:
            s.add(
                UserProfile(
                    id=uid, email=email, full_name=email.split("@")[0],
                    account_role=role, is_active=True,
                )
            )
            s.commit()
        if role == "chef":
            tok = chef_auth.issue_token(user_id=uid, email=email)["access_token"]
        else:
            tok = dev_auth.issue_token(user_id=uid, email=email)["access_token"]
        return uid, {"Authorization": f"Bearer {tok}"}

    with TestClient(app) as client:
        yield SimpleNamespace(
            client=client, app=app, session_factory=SessionLocal,
            make_user=_hdr, provider=provider,
        )
    engine.dispose()


def _restaurant_with_menu(env, hdr) -> tuple[str, str]:
    rest = env.client.post(
        "/api/v1/restaurants", headers=hdr,
        json={"name": "Agent Kitchen", "slug": f"agent-{uuid.uuid4().hex[:8]}", "currency": "INR"},
    )
    assert rest.status_code == 201, rest.text
    rest_id = rest.json()["id"]
    rid = uuid.UUID(rest_id)
    with env.session_factory() as s:
        menu = Menu(id=uuid.uuid4(), restaurant_id=rid, name="Main Menu", status="active")
        s.add(menu)
        s.flush()
        snap = RestaurantMenu(
            restaurant_id=str(rid), restaurant_name="Agent Kitchen", currency="INR",
            categories=[MenuCategory(
                category_id="mains", original_name="Mains", normalised_name="mains",
                items=[MenuItem(
                    item_id="dosa_1", original_name="Masala Dosa",
                    normalised_name="masala dosa", base_price=Decimal("120.00"),
                    dietary_type=DietaryType.VEG, availability=AvailabilityStatus.AVAILABLE,
                    source=SourceReference(image_filename="seed.json", page_number=1),
                )],
            )],
        )
        rev = MenuRevision(
            id=uuid.uuid4(), restaurant_id=rid, menu_id=menu.id, revision_number=1,
            content_hash="agent-seed-hash", snapshot=snap.model_dump(mode="json"),
            review_status="reviewed", change_reason="seed",
        )
        s.add(rev)
        s.flush()
        menu.current_published_revision_id = rev.id
        menu.current_draft_revision_id = rev.id
        s.commit()
        return rest_id, str(menu.id)


def test_agent_credit_tiers_and_weights_are_config_defaults() -> None:
    cfg = load_entitlement_config()
    assert cfg.plans[PlanCode.STARTER].entitlements.palate_ai_agent is True
    assert cfg.plans[PlanCode.STARTER].entitlements.agent_credits_monthly == 100
    assert cfg.plans[PlanCode.PROFESSIONAL].entitlements.agent_credits_monthly == 1000
    assert cfg.plans[PlanCode.ENTERPRISE].entitlements.agent_credits_monthly == 5000
    weights = cfg.credit_metering.agent_action_weights
    assert (weights.chat, weights.voice_chat, weights.insight, weights.action_execute) == (3, 5, 8, 2)
    assert cfg.credit_metering.agent_credits_status == "config_default_tbd"
    assert cfg.credit_metering.charge_on_failure is False


def test_agent_chat_charges_credits_and_validates_proposals(agent_env) -> None:
    _, hdr = agent_env.make_user("owner@agent.test")
    rest_id, menu_id = _restaurant_with_menu(agent_env, hdr)

    credits = agent_env.client.get(f"/api/v1/restaurants/{rest_id}/agent/credits", headers=hdr)
    assert credits.status_code == 200, credits.text
    assert credits.json()["allowance"] == 100
    assert credits.json()["used"] == 0
    assert credits.json()["remaining"] == 100

    chat = agent_env.client.post(
        f"/api/v1/restaurants/{rest_id}/agent/chat", headers=hdr,
        json={"message": "What should I push tonight?"},
    )
    assert chat.status_code == 200, chat.text
    body = chat.json()
    assert body["credits_used"] == 3
    assert body["credits_remaining"] == 97
    # Invalid item proposal dropped; real one kept with menu_id for execution.
    assert len(body["suggested_actions"]) == 1
    assert body["suggested_actions"][0]["item_id"] == "dosa_1"
    assert body["suggested_actions"][0]["menu_id"] == menu_id
    assert "Masala Dosa" in agent_env.provider.prompts[0]

    voice = agent_env.client.post(
        f"/api/v1/restaurants/{rest_id}/agent/chat", headers=hdr,
        json={"message": "Any slow movers?", "input_mode": "voice_chat"},
    )
    assert voice.status_code == 200
    assert voice.json()["credits_used"] == 5
    assert voice.json()["credits_remaining"] == 92


def test_agent_failed_call_not_charged(agent_env) -> None:
    _, hdr = agent_env.make_user("fail@agent.test")
    rest_id, _ = _restaurant_with_menu(agent_env, hdr)
    agent_env.app.state.intelligence_provider = _FakeAgentProvider(fail=True)
    chat = agent_env.client.post(
        f"/api/v1/restaurants/{rest_id}/agent/chat", headers=hdr,
        json={"message": "Hello?"},
    )
    assert chat.status_code == 503
    credits = agent_env.client.get(f"/api/v1/restaurants/{rest_id}/agent/credits", headers=hdr)
    assert credits.json()["used"] == 0


def test_agent_exhausted_credits_402_upgrade(agent_env) -> None:
    _, hdr = agent_env.make_user("tired@agent.test")
    rest_id, _ = _restaurant_with_menu(agent_env, hdr)
    # Seed 34 chat actions = 102 credits > 100 Starter allowance.
    with agent_env.session_factory() as s:
        for _ in range(34):
            s.add(AiInteractionEvent(
                restaurant_id=uuid.UUID(rest_id), event_type="conversation_turn",
                intent_category="palate_agent:chat",
            ))
        s.commit()
    chat = agent_env.client.post(
        f"/api/v1/restaurants/{rest_id}/agent/chat", headers=hdr,
        json={"message": "One more?"},
    )
    assert chat.status_code == 402, chat.text
    assert chat.json()["code"] == "CREDITS_EXHAUSTED"
    assert chat.json()["upgrade_required"] is True
    credits = agent_env.client.get(f"/api/v1/restaurants/{rest_id}/agent/credits", headers=hdr)
    assert credits.json()["exhausted"] is True
    assert credits.json()["remaining"] == 0


def test_agent_execute_requires_confirmation_and_charges(agent_env) -> None:
    _, hdr = agent_env.make_user("exec@agent.test")
    rest_id, menu_id = _restaurant_with_menu(agent_env, hdr)
    unconfirmed = agent_env.client.post(
        f"/api/v1/restaurants/{rest_id}/agent/actions/execute", headers=hdr,
        json={"action_type": "mark_sold_out", "menu_id": menu_id, "item_id": "dosa_1"},
    )
    assert unconfirmed.status_code == 400

    done = agent_env.client.post(
        f"/api/v1/restaurants/{rest_id}/agent/actions/execute", headers=hdr,
        json={
            "action_type": "mark_sold_out", "menu_id": menu_id, "item_id": "dosa_1",
            "item_name": "Masala Dosa", "confirmed": True,
        },
    )
    assert done.status_code == 200, done.text
    assert done.json()["executed"] is True
    assert done.json()["availability"] == "unavailable"
    assert done.json()["credits_used"] == 2
    assert done.json()["credits_remaining"] == 98


def test_agent_chef_forbidden(agent_env) -> None:
    _, hdr = agent_env.make_user("boss@agent.test")
    rest_id, _ = _restaurant_with_menu(agent_env, hdr)
    chef_uid, chef_hdr = agent_env.make_user("chef@agent.test", role="chef")
    with agent_env.session_factory() as s:
        s.add(RestaurantMembership(
            restaurant_id=uuid.UUID(rest_id), user_id=chef_uid, role="chef",
        ))
        s.commit()
    for method, url, kwargs in [
        ("GET", f"/api/v1/restaurants/{rest_id}/agent/credits", {}),
        ("POST", f"/api/v1/restaurants/{rest_id}/agent/chat", {"json": {"message": "hi"}}),
    ]:
        resp = agent_env.client.request(method, url, headers=chef_hdr, **kwargs)
        assert resp.status_code == 403, f"{method} {url}: {resp.status_code} {resp.text}"


def test_agent_usage_excluded_from_ask_palate_analytics(agent_env) -> None:
    from datetime import datetime, timedelta, timezone

    from backend.app.services.analytics.ai_telemetry import get_ask_palate_analytics
    from backend.app.services.analytics.timezone_utils import DateWindow

    _, hdr = agent_env.make_user("stats@agent.test")
    rest_id, _ = _restaurant_with_menu(agent_env, hdr)
    agent_env.client.post(
        f"/api/v1/restaurants/{rest_id}/agent/chat", headers=hdr,
        json={"message": "Push what?"},
    )
    now = datetime.now(timezone.utc)
    from zoneinfo import ZoneInfo

    window = DateWindow(
        tz=ZoneInfo("Asia/Kolkata"), tz_name="Asia/Kolkata",
        start_date=(now - timedelta(days=1)).date(),
        end_date=now.date(), start_utc=now - timedelta(days=1), end_utc=now + timedelta(hours=1),
        prev_start_utc=now - timedelta(days=2), prev_end_utc=now - timedelta(days=1),
        days=2,
    )
    with agent_env.session_factory() as s:
        stats = get_ask_palate_analytics(s, restaurant_id=uuid.UUID(rest_id), window=window)
        agent_rows = s.scalars(
            select(AiInteractionEvent).where(
                AiInteractionEvent.intent_category.like("palate_agent:%")
            )
        ).all()
    assert len(agent_rows) == 1
    assert stats["conversation_turns"] == 0
