"""Authentication routes delegating to Supabase Auth and JWT verification."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from backend.app.api.schemas import (
    DevLoginRequest,
    LoginRequest,
    RecoverPasswordRequest,
    RefreshRequest,
    SignUpRequest,
    UserProfileResponse,
)
from backend.app.auth.dependencies import AuthenticatedUser, get_current_user, get_db_session
from backend.app.auth.supabase_auth_client import AuthClientError, AuthProviderClient
from backend.app.db.models import UserProfile

router = APIRouter(prefix="/auth", tags=["auth"])


def _get_auth_client(request: Request) -> AuthProviderClient:
    client: AuthProviderClient | None = getattr(request.app.state, "auth_client", None)
    if client is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase Auth client is not configured.",
        )
    return client


@router.post("/signup", status_code=status.HTTP_201_CREATED)
def sign_up(body: SignUpRequest, request: Request):
    client = _get_auth_client(request)
    try:
        return client.sign_up(body.email, body.password, body.full_name)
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
        return client.recover_password(body.email)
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


@router.post("/dev-login")
def dev_login(body: DevLoginRequest, request: Request):
    """Development-only login endpoint (404 outside PALATE_ENV=local + PALATE_ENABLE_DEV_AUTH=true)."""
    settings = request.app.state.settings
    dev_mgr = getattr(request.app.state, "dev_auth_manager", None)
    if settings.palate_env != "local" or dev_mgr is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found.")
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
    )
