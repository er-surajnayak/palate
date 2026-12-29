"""Authentication routes delegating to Supabase Auth and JWT verification."""

from __future__ import annotations

from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.api.schemas import (
    DevLoginRequest,
    LoginRequest,
    RecoverPasswordRequest,
    RefreshRequest,
    SignUpRequest,
    UserProfileResponse,
)
from backend.app.auth.dependencies import (
    AuthenticatedUser,
    RestaurantRole,
    get_current_user,
    get_db_session,
)
from backend.app.auth.password_auth import verify_password
from backend.app.auth.supabase_auth_client import AuthClientError, AuthProviderClient
from backend.app.db.models import Restaurant, RestaurantMembership, UserProfile

router = APIRouter(prefix="/auth", tags=["auth"])


def _get_auth_client(request: Request) -> AuthProviderClient:
    client: AuthProviderClient | None = getattr(request.app.state, "auth_client", None)
    if client is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase Auth client is not configured.",
        )
    return client



_ALLOWED_REDIRECT_PATHS = {"/reset-password", "/login"}


def _validated_redirect(request: Request, redirect_to: str | None) -> str | None:
    """Only honour redirects to our own allowlisted origins + auth paths.

    Origin allowlist = PALATE_CORS_ORIGINS (the deployed frontend origins).
    Anything else returns None so Supabase falls back to its Site URL —
    never an open redirect, and recovery mail still sends.
    """
    if not redirect_to:
        return None
    parsed = urlparse(redirect_to)
    if parsed.scheme not in {"https", "http"} or parsed.path not in _ALLOWED_REDIRECT_PATHS:
        return None
    if parsed.query or parsed.fragment:
        return None
    settings = getattr(request.app.state, "settings", None)
    origins = {
        o.strip().rstrip("/")
        for o in (getattr(settings, "palate_cors_origins", "") or "").split(",")
        if o.strip()
    }
    origin = f"{parsed.scheme}://{parsed.netloc}"
    return redirect_to if origin in origins else None

@router.post("/signup", status_code=status.HTTP_201_CREATED)
def sign_up(body: SignUpRequest, request: Request):
    client = _get_auth_client(request)
    try:
        return client.sign_up(body.email, body.password, body.full_name, _validated_redirect(request, body.redirect_to))
    except AuthClientError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/login")
def login(body: LoginRequest, request: Request):
    client = _get_auth_client(request)
    try:
        return client.sign_in_with_password(body.email, body.password)
    except AuthClientError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc


@router.post("/refresh")
def refresh(body: RefreshRequest, request: Request):
    client = _get_auth_client(request)
    try:
        return client.refresh_session(body.refresh_token)
    except AuthClientError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc


@router.post("/recover")
def recover_password(body: RecoverPasswordRequest, request: Request):
    client = _get_auth_client(request)
    try:
        return client.recover_password(body.email, _validated_redirect(request, body.redirect_to))
    except AuthClientError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/logout")
def logout_session(
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
):
    """Revoke Supabase session if a live auth client & bearer token are active."""
    client = getattr(request.app.state, "auth_client", None)
    auth_header = request.headers.get("Authorization", "")
    token = auth_header.split(" ", 1)[1].strip() if " " in auth_header else ""
    if client is not None and token and hasattr(client, "sign_out"):
        try:
            client.sign_out(token)
        except Exception:
            pass
    return {"status": "signed_out", "user_id": str(user.user_id)}


@router.get("/google-url")
def google_oauth_url(redirect_to: str, request: Request):
    client = _get_auth_client(request)
    return {"url": client.get_google_oauth_url(redirect_to)}


@router.get("/mode")
def auth_mode(request: Request):
    dev_mgr = getattr(request.app.state, "dev_auth_manager", None)
    # Truthful readiness: Google must be enabled in Supabase, not merely
    # configured with a URL + anon key. Same response shape as before.
    client = getattr(request.app.state, "auth_client", None)
    google_ready = False
    checker = getattr(client, "google_provider_enabled", None)
    if callable(checker):
        try:
            google_ready = bool(checker())
        except Exception:
            google_ready = False
    return {
        "mode": "development" if dev_mgr is not None else "live",
        "dev_auth_enabled": dev_mgr is not None,
        "google_oauth_ready": google_ready,
    }


@router.post("/chef-login")
def chef_login(
    body: LoginRequest,
    request: Request,
    session: Session = Depends(get_db_session),
):
    """Dedicated password-authenticated login for Kitchen Manager (internal role='chef') accounts."""
    norm_email = body.email.strip().lower()
    profile = session.scalar(select(UserProfile).where(UserProfile.email == norm_email))
    if (
        profile is None
        or profile.account_role != "chef"
        or not profile.is_active
        or not verify_password(body.password, profile.password_hash)
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Kitchen Manager email or password.",
        )

    restaurants = session.execute(
        select(Restaurant)
        .join(RestaurantMembership, RestaurantMembership.restaurant_id == Restaurant.id)
        .where(
            RestaurantMembership.user_id == profile.id,
            RestaurantMembership.role == RestaurantRole.CHEF.value,
            Restaurant.status == "active",
        )
        .order_by(Restaurant.created_at.asc())
    ).scalars().all()
    if not restaurants:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No restaurant is assigned to this Kitchen Manager account. Contact your restaurant manager.",
        )

    issuer = getattr(request.app.state, "chef_auth_manager", None) or getattr(
        request.app.state, "dev_auth_manager", None
    )
    if issuer is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Kitchen Manager token issuer is not configured.",
        )

    token_data = issuer.issue_token(
        email=profile.email,
        full_name=profile.full_name,
        user_id=profile.id,
    )
    token_data["user"]["account_role"] = "chef"
    token_data["restaurants"] = [
        {"id": str(r.id), "name": r.name, "slug": r.slug} for r in restaurants
    ]
    return token_data


@router.post("/dev-login")
def dev_login(
    body: DevLoginRequest,
    request: Request,
    session: Session = Depends(get_db_session),
):
    """Development-only login endpoint (404 outside PALATE_ENV=local + PALATE_ENABLE_DEV_AUTH=true)."""
    settings = request.app.state.settings
    dev_mgr = getattr(request.app.state, "dev_auth_manager", None)
    if settings.palate_env != "local" or dev_mgr is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found.")
    existing = session.scalar(
        select(UserProfile).where(UserProfile.email == body.email.strip().lower())
    )
    if existing is not None and existing.account_role == "chef":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Kitchen Manager accounts must sign in through Kitchen Manager sign in.",
        )
    return dev_mgr.issue_token(email=body.email, full_name=body.full_name)


@router.get("/me", response_model=UserProfileResponse)
def get_me(
    user: AuthenticatedUser = Depends(get_current_user),
    session: Session = Depends(get_db_session),
):
    profile = session.get(UserProfile, user.user_id)
    if profile is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User profile not found.")
    return UserProfileResponse(
        id=profile.id,
        email=profile.email,
        full_name=profile.full_name,
        is_active=profile.is_active,
        account_role=profile.account_role or "standard",
    )
