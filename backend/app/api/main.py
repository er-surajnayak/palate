"""FastAPI application factory, lifespan, middleware, and centralized error handling."""

from __future__ import annotations

from contextlib import asynccontextmanager
from functools import lru_cache
import logging
import hmac
import os
from pathlib import Path
import re
import uuid

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from backend.app.api.rate_limit import SlidingWindowRateLimiter
from backend.app.api.routers import (
    agent,
    analytics,
    audio,
    auth,
    billing,
    changesets,
    conversations,
    ingestion,
    menus,
    orders,
    public,
    qr,
    restaurants,
    studio,
    subscription_entitlements,
    tables,
)
from backend.app.api.schemas import ErrorResponse, HealthResponse
from backend.app.auth.dev_auth import DevAuthManager
from backend.app.auth.jwt_verifier import SupabaseJWKSValidator, TokenVerifier
from backend.app.auth.password_auth import ChefAuthManager, CompositeTokenVerifier
from backend.app.auth.supabase_auth_client import AuthProviderClient, SupabaseAuthClient
from backend.app.core.config import Settings, get_settings
from backend.app.core.error_alerting import ErrorAlerter
from backend.app.db.session import create_db_engine, create_session_factory
from backend.app.services.orders import OrderEventBroker
from backend.app.services.persistence import ConcurrencyConflictError
from backend.app.services.subscriptions import (
    EntitlementDeniedError,
    SubscriptionConflictError,
    SubscriptionForbiddenError,
    SubscriptionMissingError,
    load_entitlement_config,
)
from backend.app.storage import LocalObjectStorage, ObjectStorage, StorageSecurityError, SupabaseObjectStorage

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def _expected_migration_heads() -> frozenset[str]:
    """Alembic script heads for this release (empty if unreadable).

    ``scripts/start_staging.py`` already fails closed on head mismatch at
    boot; /ready re-checks so post-boot schema drift (or a direct uvicorn
    start bypassing the preflight) also reports not-ready.
    """
    try:
        from alembic.config import Config
        from alembic.script import ScriptDirectory

        ini_path = Path(__file__).resolve().parents[3] / "alembic.ini"
        return frozenset(ScriptDirectory.from_config(Config(str(ini_path))).get_heads())
    except Exception:
        logger.warning("Could not read Alembic migration heads for /ready.")
        return frozenset()


class ConversationAccessLogFilter(logging.Filter):
    """Redact conversation bearer tokens from Uvicorn's standard access log."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) == 5 and isinstance(args[2], str):
            path = re.sub(r"(/public/restaurants/[^/?]+/conversations/)[^/?]+", r"\1[redacted]", args[2])
            record.args = (args[0], args[1], path, args[3], args[4])
        return True


def create_app(
    *,
    settings: Settings | None = None,
    token_verifier: TokenVerifier | None = None,
    auth_client: AuthProviderClient | None = None,
    object_storage: ObjectStorage | None = None,
    session_factory=None,
    intelligence_provider=None,
) -> FastAPI:
    cfg = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        engine = None
        if session_factory is None and cfg.database_url:
            engine = create_db_engine(cfg)
            app.state.session_factory = create_session_factory(engine)
        yield
        if engine is not None:
            engine.dispose()

    app = FastAPI(
        title="Palate API",
        version="0.2.0",
        description="Palate by NayakLabs — AI-powered restaurant menu ingestion & management API",
        lifespan=lifespan,
    )

    access_logger = logging.getLogger("uvicorn.access")
    if not any(isinstance(item, ConversationAccessLogFilter) for item in access_logger.filters):
        access_logger.addFilter(ConversationAccessLogFilter())

    app.state.settings = cfg
    # Env-gated unhandled-error webhook; strict no-op when URL unset.
    app.state.error_alerter = ErrorAlerter.from_settings(cfg)
    # Fail fast if entitlement config JSON or env override is invalid or introduces a free plan.
    app.state.entitlement_config = load_entitlement_config(cfg)
    app.state.session_factory = session_factory
    app.state.ingest_rate_limiter = SlidingWindowRateLimiter(
        max_requests=cfg.palate_rate_limit_ingest_per_min, window_seconds=60
    )
    app.state.chat_rate_limiter = SlidingWindowRateLimiter(
        max_requests=cfg.palate_rate_limit_chat_per_min, window_seconds=60
    )
    app.state.insights_rate_limiter = SlidingWindowRateLimiter(
        max_requests=6, window_seconds=3600
    )
    app.state.order_broker = OrderEventBroker()
    app.state.intelligence_provider = intelligence_provider

    app.state.dev_auth_manager = None
    primary_verifier: TokenVerifier | None = None
    if token_verifier is not None:
        primary_verifier = token_verifier
    elif cfg.palate_env == "local" and cfg.palate_enable_dev_auth:
        dev_mgr = DevAuthManager()
        app.state.dev_auth_manager = dev_mgr
        primary_verifier = dev_mgr
    elif cfg.supabase_url:
        primary_verifier = SupabaseJWKSValidator(
            supabase_url=cfg.supabase_url, audience=cfg.supabase_jwt_audience
        )

    chef_jwt_secret = (cfg.palate_chef_jwt_secret or "").strip()
    if len(chef_jwt_secret) >= 32:
        chef_mgr = ChefAuthManager(secret=chef_jwt_secret)
        app.state.chef_auth_manager = chef_mgr
        app.state.token_verifier = CompositeTokenVerifier(
            primary=primary_verifier,
            chef_verifier=chef_mgr,
        )
    elif app.state.dev_auth_manager is not None:
        app.state.chef_auth_manager = app.state.dev_auth_manager
        app.state.token_verifier = primary_verifier
    else:
        app.state.chef_auth_manager = None
        app.state.token_verifier = primary_verifier

    if auth_client is not None:
        app.state.auth_client = auth_client
    elif cfg.supabase_url and cfg.supabase_anon_key:
        app.state.auth_client = SupabaseAuthClient(cfg.supabase_url, cfg.supabase_anon_key)
    else:
        app.state.auth_client = None

    if object_storage is not None:
        app.state.object_storage = object_storage
    elif cfg.palate_storage_backend == "supabase" and cfg.supabase_url and cfg.supabase_service_role_key:
        app.state.object_storage = SupabaseObjectStorage(
            supabase_url=cfg.supabase_url,
            service_role_key=cfg.supabase_service_role_key,
            bucket=cfg.supabase_storage_bucket,
            max_size_mb=cfg.palate_max_file_size_mb,
        )
    else:
        app.state.object_storage = LocalObjectStorage(
            root_dir=cfg.palate_local_storage_dir,
            max_size_mb=cfg.palate_max_file_size_mb,
        )

    origins = [o.strip() for o in cfg.palate_cors_origins.split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "Idempotency-Key",
            "X-Request-ID",
            "X-Palate-Session-Token",
            "X-Palate-Order-Session",
        ],
        expose_headers=["X-Palate-Order-Session"],
    )

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        staging_token = os.environ.get("PALATE_STAGING_PROXY_TOKEN")
        if staging_token and request.url.path not in {"/health", "/ready"}:
            supplied = request.headers.get("x-palate-staging-proxy-token", "")
            if not hmac.compare_digest(supplied.encode(), staging_token.encode()):
                return JSONResponse({"detail": "Tester access required."}, status_code=403,
                                    headers={"Cache-Control": "no-store"})
        req_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        if "/conversations" in request.url.path:
            req_id = uuid.uuid4().hex
        request.state.request_id = req_id
        if cfg.palate_env == "production" and "/conversations/" in request.url.path and not request.url.path.rstrip("/").endswith(
            ("/conversations/session", "/conversations/messages", "/conversations/messages/stream")
        ):
            return JSONResponse({"detail": "Use the session header."}, status_code=404,
                                headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})
        response = await call_next(request)
        response.headers["X-Request-ID"] = req_id
        path = request.url.path
        if path.startswith("/api/v1/public/restaurants/") and "/conversations" in path:
            response.headers["Cache-Control"] = "no-store"
            response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException):
        return JSONResponse(
            status_code=exc.status_code,
            content=ErrorResponse(
                error="http_error",
                detail=exc.detail,
                request_id=getattr(request.state, "request_id", None),
            ).model_dump(),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=ErrorResponse(
                error="validation_error",
                detail="Invalid conversation request." if "/conversations" in request.url.path else exc.errors(),
                request_id=getattr(request.state, "request_id", None),
            ).model_dump(),
        )

    @app.exception_handler(EntitlementDeniedError)
    async def entitlement_denied_handler(request: Request, exc: EntitlementDeniedError):
        return JSONResponse(
            status_code=exc.http_status,
            content=exc.to_error_payload(
                request_id=getattr(request.state, "request_id", None),
            ),
        )

    @app.exception_handler(SubscriptionConflictError)
    async def subscription_conflict_handler(request: Request, exc: SubscriptionConflictError):
        return JSONResponse(
            status_code=exc.http_status,
            content={
                "error": "subscription_conflict",
                "code": exc.code.value,
                "detail": exc.detail,
                "current_usage": exc.current_usage,
                "limit": exc.limit,
                "request_id": getattr(request.state, "request_id", None),
            },
        )

    @app.exception_handler(SubscriptionForbiddenError)
    async def subscription_forbidden_handler(request: Request, exc: SubscriptionForbiddenError):
        return JSONResponse(
            status_code=exc.http_status,
            content={
                "error": "entitlement_denied",
                "code": exc.code.value,
                "detail": exc.detail,
                "upgrade_required": False,
                "request_id": getattr(request.state, "request_id", None),
            },
        )

    @app.exception_handler(SubscriptionMissingError)
    async def subscription_missing_handler(request: Request, exc: SubscriptionMissingError):
        return JSONResponse(
            status_code=exc.http_status,
            content={
                "error": "entitlement_denied",
                "code": exc.code.value,
                "detail": exc.detail,
                "upgrade_required": True,
                "request_id": getattr(request.state, "request_id", None),
            },
        )

    @app.exception_handler(ConcurrencyConflictError)
    async def concurrency_exception_handler(request: Request, exc: ConcurrencyConflictError):
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content=ErrorResponse(
                error="concurrency_conflict",
                detail=str(exc),
                request_id=getattr(request.state, "request_id", None),
            ).model_dump(),
        )

    @app.exception_handler(LookupError)
    async def lookup_exception_handler(request: Request, exc: LookupError):
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content=ErrorResponse(
                error="not_found",
                detail=str(exc),
                request_id=getattr(request.state, "request_id", None),
            ).model_dump(),
        )

    @app.exception_handler(KeyError)
    async def key_error_handler(request: Request, exc: KeyError):
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content=ErrorResponse(
                error="not_found",
                detail=str(exc),
                request_id=getattr(request.state, "request_id", None),
            ).model_dump(),
        )

    @app.exception_handler(StorageSecurityError)
    async def storage_security_handler(request: Request, exc: StorageSecurityError):
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content=ErrorResponse(
                error="storage_security_error",
                detail=str(exc),
                request_id=getattr(request.state, "request_id", None),
            ).model_dump(),
        )

    @app.exception_handler(ValueError)
    async def value_error_handler(request: Request, exc: ValueError):
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content=ErrorResponse(
                error="bad_request",
                detail=str(exc),
                request_id=getattr(request.state, "request_id", None),
            ).model_dump(),
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        is_conversation = request.url.path.startswith("/api/v1/public/restaurants/") and "/conversations" in request.url.path
        if is_conversation:
            # Exception strings and stack traces can contain token-bearing URLs.
            logger.error("Unhandled conversation error on request %s", getattr(request.state, "request_id", None))
        else:
            logger.exception("Unhandled error on request %s", getattr(request.state, "request_id", None))
        # Fire-and-forget alert (no-op unless webhook env is set). Only the
        # route template is sent, never the concrete path/query/headers.
        alerter = getattr(request.app.state, "error_alerter", None)
        if alerter is not None:
            route = request.scope.get("route")
            alerter.notify_unhandled_error(
                request_id=getattr(request.state, "request_id", None),
                method=request.method,
                route_template=getattr(route, "path_format", None)
                or getattr(route, "path", None),
                error_type=type(exc).__name__,
            )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}
            if is_conversation
            else None,
            content=ErrorResponse(
                error="internal_server_error",
                detail="An unexpected internal error occurred.",
                request_id=getattr(request.state, "request_id", None),
            ).model_dump(),
        )

    @app.get("/health", response_model=HealthResponse, tags=["health"])
    def health():
        return HealthResponse(status="ok")

    @app.get("/ready", response_model=HealthResponse, tags=["health"])
    def ready(request: Request):
        factory = getattr(request.app.state, "session_factory", None)
        if factory is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Database session factory is not initialized.",
            )
        session = factory()
        try:
            session.execute(text("SELECT 1"))
            # Schema-head check: SELECT 1 alone reports ready against a
            # database migrated past/behind this release. When an
            # alembic_version table exists its heads must match this
            # release; in production a missing table is also not-ready.
            # Local/test databases built with create_all have no
            # alembic_version and stay ready on connectivity alone.
            # Head values are never exposed on this unauthenticated route.
            try:
                current_heads = {
                    str(row[0])
                    for row in session.execute(
                        text("SELECT version_num FROM alembic_version")
                    ).fetchall()
                }
            except SQLAlchemyError:
                session.rollback()
                if cfg.palate_env == "production":
                    raise HTTPException(
                        status_code=503,
                        detail="Database schema is not at the expected migration head.",
                    ) from None
                return HealthResponse(status="ready", database="connected")
            expected_heads = _expected_migration_heads()
            if expected_heads and current_heads != set(expected_heads):
                raise HTTPException(
                    status_code=503,
                    detail="Database schema is not at the expected migration head.",
                )
            return HealthResponse(status="ready", database="connected")
        except HTTPException:
            raise
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Database is unavailable.") from None
        finally:
            session.close()

    api_v1_prefix = "/api/v1"
    app.include_router(auth.router, prefix=api_v1_prefix)
    app.include_router(audio.router, prefix=api_v1_prefix)
    app.include_router(restaurants.router, prefix=api_v1_prefix)
    app.include_router(studio.router, prefix=api_v1_prefix)
    app.include_router(tables.router, prefix=api_v1_prefix)
    app.include_router(qr.router, prefix=api_v1_prefix)
    app.include_router(menus.router, prefix=api_v1_prefix)
    app.include_router(menus.chef_menu_router, prefix=api_v1_prefix)
    app.include_router(ingestion.router, prefix=api_v1_prefix)
    app.include_router(changesets.router, prefix=api_v1_prefix)
    app.include_router(public.router, prefix=api_v1_prefix)
    app.include_router(orders.router, prefix=api_v1_prefix)
    app.include_router(billing.router, prefix=api_v1_prefix)
    app.include_router(subscription_entitlements.router, prefix=api_v1_prefix)
    app.include_router(analytics.router, prefix=api_v1_prefix)
    app.include_router(agent.router, prefix=api_v1_prefix)
    app.include_router(conversations.router, prefix=api_v1_prefix)

    return app


app = create_app()
