"""Secure scrypt password hashing, Kitchen Manager JWT auth, and scoped account provisioning."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time
import uuid

import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.auth.jwt_verifier import AuthenticationError, TokenVerifier, VerifiedTokenClaims
from backend.app.db.models import Restaurant, RestaurantMembership, UserProfile

_SCRYPT_N = 16384
_SCRYPT_R = 8
_SCRYPT_P = 1
_DKLEN = 32
_MIN_PASSWORD_LEN = 8
_MIN_JWT_SECRET_LEN = 32
_CHEF_TOKEN_TTL_SECONDS = 12 * 3600


def hash_password(password: str) -> str:
    """Hash a plaintext password using scrypt with a unique 16-byte random salt."""
    if not password or len(password) < _MIN_PASSWORD_LEN:
        raise ValueError(f"Password must be at least {_MIN_PASSWORD_LEN} characters.")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_DKLEN,
    )
    salt_b64 = base64.b64encode(salt).decode("ascii")
    hash_b64 = base64.b64encode(digest).decode("ascii")
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt_b64}${hash_b64}"


def verify_password(password: str, stored_hash: str | None) -> bool:
    """Verify a plaintext password against a stored scrypt hash in constant time."""
    if not password or not stored_hash:
        return False
    parts = stored_hash.split("$")
    if len(parts) != 6 or parts[0] != "scrypt":
        return False
    try:
        n = int(parts[1])
        r = int(parts[2])
        p = int(parts[3])
        salt = base64.b64decode(parts[4].encode("ascii"))
        expected = base64.b64decode(parts[5].encode("ascii"))
    except (ValueError, TypeError):
        return False
    actual = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=n,
        r=r,
        p=p,
        dklen=len(expected),
    )
    return hmac.compare_digest(actual, expected)


class ChefAuthManager:
    """Issues and verifies HS256 JWTs strictly for dedicated Kitchen Manager (role='chef') accounts."""

    ISSUER = "https://chef.palate.internal/auth/v1"
    AUDIENCE = "authenticated"

    def __init__(self, *, secret: str, ttl_seconds: int = _CHEF_TOKEN_TTL_SECONDS) -> None:
        clean_secret = (secret or "").strip()
        if len(clean_secret) < _MIN_JWT_SECRET_LEN:
            raise ValueError(
                f"PALATE_CHEF_JWT_SECRET must be at least {_MIN_JWT_SECRET_LEN} characters."
            )
        self._secret = clean_secret
        self._ttl_seconds = ttl_seconds

    def issue_token(
        self,
        *,
        email: str,
        full_name: str | None = None,
        user_id: uuid.UUID,
    ) -> dict:
        now = int(time.time())
        payload = {
            "sub": str(user_id),
            "email": email,
            "aud": self.AUDIENCE,
            "iss": self.ISSUER,
            "iat": now,
            "exp": now + self._ttl_seconds,
            "account_role": "chef",
            "user_metadata": {"full_name": full_name} if full_name else {},
        }
        access_token = jwt.encode(payload, self._secret, algorithm="HS256")
        return {
            "access_token": access_token,
            "token_type": "bearer",
            "expires_in": self._ttl_seconds,
            "user": {
                "id": str(user_id),
                "email": email,
                "full_name": full_name,
                "account_role": "chef",
            },
        }

    def verify(self, token: str) -> VerifiedTokenClaims:
        try:
            payload = jwt.decode(
                token,
                self._secret,
                algorithms=["HS256"],
                audience=self.AUDIENCE,
                issuer=self.ISSUER,
                options={
                    "verify_signature": True,
                    "verify_exp": True,
                    "verify_aud": True,
                    "verify_iss": True,
                    "require": ["exp", "sub", "aud", "iss"],
                },
            )
        except jwt.ExpiredSignatureError as exc:
            raise AuthenticationError("Kitchen Manager session expired. Please sign in again.") from exc
        except jwt.InvalidTokenError as exc:
            raise AuthenticationError(f"Invalid Kitchen Manager token: {exc}") from exc

        if payload.get("account_role") != "chef":
            raise AuthenticationError("Invalid Kitchen Manager token role.")

        try:
            user_id = uuid.UUID(str(payload["sub"]))
        except ValueError as exc:
            raise AuthenticationError("Token 'sub' claim is not a valid UUID.") from exc

        return VerifiedTokenClaims(
            user_id=user_id,
            email=payload.get("email"),
            role="chef",
            raw_claims=payload,
        )


class CompositeTokenVerifier:
    """Routes JWT verification strictly by issuer without cross-provider fallback."""

    def __init__(
        self,
        *,
        primary: TokenVerifier | None,
        chef_verifier: ChefAuthManager | None,
    ) -> None:
        self._primary = primary
        self._chef_verifier = chef_verifier

    def verify(self, token: str) -> VerifiedTokenClaims:
        try:
            unverified = jwt.decode(
                token,
                options={
                    "verify_signature": False,
                    "verify_exp": False,
                    "verify_aud": False,
                    "verify_iss": False,
                },
            )
        except jwt.InvalidTokenError as exc:
            raise AuthenticationError(f"Malformed access token: {exc}") from exc

        iss = unverified.get("iss")
        if iss == ChefAuthManager.ISSUER:
            if self._chef_verifier is None:
                raise AuthenticationError("Kitchen Manager token verifier is not configured.")
            return self._chef_verifier.verify(token)

        if self._primary is None:
            raise AuthenticationError("Authentication verifier is not configured.")
        return self._primary.verify(token)


def provision_chef_account(
    session: Session,
    *,
    email: str,
    password: str,
    full_name: str = "Kitchen Manager",
    restaurant_ids: list[uuid.UUID] | None = None,
    allow_multi_restaurant: bool = False,
) -> UserProfile:
    """Idempotently create or update a Kitchen Manager scoped to explicit restaurant IDs only.

    Fails closed if restaurant_ids is missing/empty (never assigns all active restaurants).
    """
    if not restaurant_ids:
        raise ValueError("At least one explicit restaurant_id is required to provision a Kitchen Manager.")

    unique_rest_ids = list(dict.fromkeys(restaurant_ids))
    if not allow_multi_restaurant and len(unique_rest_ids) > 1:
        raise ValueError("A Kitchen Manager account must be scoped to a single restaurant.")

    norm_email = email.strip().lower()
    if not norm_email or "@" not in norm_email:
        raise ValueError("A valid email address is required.")

    # Validate every target restaurant exists
    for rest_id in unique_rest_ids:
        restaurant = session.get(Restaurant, rest_id)
        if restaurant is None:
            raise ValueError(f"Restaurant '{rest_id}' does not exist.")

    pw_hash = hash_password(password)
    clean_name = full_name.strip() if full_name and full_name.strip() else "Kitchen Manager"

    profile = session.scalar(select(UserProfile).where(UserProfile.email == norm_email))
    if profile is not None:
        if profile.account_role != "chef":
            raise ValueError("Email belongs to an existing non-kitchen account.")
        existing_memberships = list(
            session.scalars(
                select(RestaurantMembership).where(RestaurantMembership.user_id == profile.id)
            ).all()
        )
        other_rest_ids = [
            m.restaurant_id for m in existing_memberships if m.restaurant_id not in unique_rest_ids
        ]
        if other_rest_ids and not allow_multi_restaurant:
            raise ValueError(
                "Kitchen Manager email is already assigned to another restaurant. Use a dedicated email."
            )
        profile.password_hash = pw_hash
        profile.account_role = "chef"
        profile.is_active = True
        profile.full_name = clean_name
        session.flush()
    else:
        profile = UserProfile(
            id=uuid.uuid4(),
            email=norm_email,
            full_name=clean_name,
            password_hash=pw_hash,
            account_role="chef",
            is_active=True,
        )
        session.add(profile)
        session.flush()

    for rest_id in unique_rest_ids:
        existing = session.scalar(
            select(RestaurantMembership).where(
                RestaurantMembership.restaurant_id == rest_id,
                RestaurantMembership.user_id == profile.id,
            )
        )
        if existing is None:
            session.add(
                RestaurantMembership(
                    restaurant_id=rest_id,
                    user_id=profile.id,
                    role="chef",
                )
            )
        elif existing.role != "chef":
            existing.role = "chef"

    session.flush()
    return profile
