"""Authentication and role-based authorization dependencies for FastAPI."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import uuid

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.auth.jwt_verifier import AuthenticationError, TokenVerifier
from backend.app.auth.password_auth import ChefAuthManager
from backend.app.db.models import RestaurantMembership, UserProfile

_bearer_scheme = HTTPBearer(auto_error=False)


class RestaurantRole(str, Enum):
    OWNER = "owner"
    MANAGER = "manager"
    STAFF = "staff"
    CHEF = "chef"


ROLE_LEVEL: dict[RestaurantRole, int] = {
    RestaurantRole.CHEF: 0,
    RestaurantRole.STAFF: 1,
    RestaurantRole.MANAGER: 2,
    RestaurantRole.OWNER: 3,
}


@dataclass(frozen=True)
class AuthenticatedUser:
    user_id: uuid.UUID
    email: str
    account_role: str = "standard"


@dataclass(frozen=True)
class RestaurantAccessContext:
    user: AuthenticatedUser
    restaurant_id: uuid.UUID
    role: RestaurantRole


def get_db_session(request: Request) -> Session:
    """Yield a transactional SQLAlchemy session from app state."""
    factory = request.app.state.session_factory
    session: Session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_token_verifier(request: Request) -> TokenVerifier:
    verifier: TokenVerifier | None = getattr(request.app.state, "token_verifier", None)
    if verifier is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication verifier is not configured.",
        )
    return verifier


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    verifier: TokenVerifier = Depends(get_token_verifier),
    session: Session = Depends(get_db_session),
) -> AuthenticatedUser:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid Bearer token.",
        )

    try:
        claims = verifier.verify(credentials.credentials)
    except AuthenticationError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc

    is_chef_issuer = claims.raw_claims.get("iss") == ChefAuthManager.ISSUER
    profile = session.get(UserProfile, claims.user_id)
    if is_chef_issuer:
        if profile is None or profile.account_role != "chef":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid Kitchen Manager session.",
            )
    elif profile is None:
        email = claims.email or f"{claims.user_id}@unknown.local"
        profile = UserProfile(
            id=claims.user_id,
            email=email,
            full_name=claims.raw_claims.get("user_metadata", {}).get("full_name")
            if isinstance(claims.raw_claims.get("user_metadata"), dict)
            else None,
            account_role="standard",
        )
        session.add(profile)
        session.flush()

    if not profile.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive.",
        )

    return AuthenticatedUser(
        user_id=profile.id,
        email=profile.email,
        account_role=profile.account_role or "standard",
    )


def require_non_chef_user(
    user: AuthenticatedUser = Depends(get_current_user),
) -> AuthenticatedUser:
    """Block dedicated Kitchen Manager accounts from accessing Owner/Management endpoints."""
    if getattr(user, "account_role", "standard") == "chef":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: Kitchen Manager accounts cannot access owner resources.",
        )
    return user


def require_chef_user(
    user: AuthenticatedUser = Depends(get_current_user),
) -> AuthenticatedUser:
    """Allow only dedicated Kitchen Manager (role='chef') accounts."""
    if user.account_role != "chef":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: requires a Kitchen Manager account.",
        )
    return user


def require_chef_restaurant_access(
    restaurant_id: uuid.UUID,
    user: AuthenticatedUser = Depends(require_chef_user),
    session: Session = Depends(get_db_session),
) -> RestaurantAccessContext:
    """Verify the authenticated Kitchen Manager is assigned to the requested restaurant."""
    membership = session.scalar(
        select(RestaurantMembership).where(
            RestaurantMembership.restaurant_id == restaurant_id,
            RestaurantMembership.user_id == user.user_id,
            RestaurantMembership.role == RestaurantRole.CHEF.value,
        )
    )
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: Kitchen Manager is not assigned to this restaurant.",
        )
    return RestaurantAccessContext(
        user=user,
        restaurant_id=restaurant_id,
        role=RestaurantRole.CHEF,
    )


def require_restaurant_role(minimum_role: RestaurantRole):
    """Enforce restaurant-scoped RBAC derived from authenticated user + DB membership."""

    def _dependency(
        restaurant_id: uuid.UUID,
        user: AuthenticatedUser = Depends(require_non_chef_user),
        session: Session = Depends(get_db_session),
    ) -> RestaurantAccessContext:
        stmt = select(RestaurantMembership).where(
            RestaurantMembership.restaurant_id == restaurant_id,
            RestaurantMembership.user_id == user.user_id,
        )
        membership = session.scalar(stmt)
        if membership is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: user is not a member of this restaurant.",
            )

        try:
            user_role = RestaurantRole(membership.role)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Invalid membership role.",
            ) from exc

        if ROLE_LEVEL[user_role] < ROLE_LEVEL[minimum_role]:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Insufficient permissions: requires '{minimum_role.value}' role or higher.",
            )

        return RestaurantAccessContext(
            user=user,
            restaurant_id=restaurant_id,
            role=user_role,
        )

    return _dependency
