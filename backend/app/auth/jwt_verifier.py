"""JWT & JWKS token verification for Supabase Auth and provider-independent testing."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol
import uuid

import jwt
from jwt import PyJWKClient


class AuthenticationError(Exception):
    """Raised when a bearer token is missing, malformed, expired, or fails signature/claim checks."""


@dataclass(frozen=True)
class VerifiedTokenClaims:
    """Verified identity extracted from a cryptographically validated JWT."""

    user_id: uuid.UUID
    email: str | None
    role: str | None
    raw_claims: dict[str, Any]


class TokenVerifier(Protocol):
    """Protocol for access-token verification (supports JWKS or deterministic test doubles)."""

    def verify(self, token: str) -> VerifiedTokenClaims:
        ...


class SupabaseJWKSValidator:
    """Validates Supabase Auth JWTs using cached JWKS (supporting key rotation)."""

    def __init__(
        self,
        *,
        supabase_url: str,
        audience: str = "authenticated",
        jwks_cache_ttl: int = 300,
    ) -> None:
        base = supabase_url.rstrip("/")
        if not base:
            raise ValueError("SUPABASE_URL is required for SupabaseJWKSValidator.")
        self.issuer = f"{base}/auth/v1"
        self.audience = audience
        self.jwks_url = f"{self.issuer}/.well-known/jwks.json"
        self._jwk_client = PyJWKClient(self.jwks_url, cache_jwk_set=True, lifespan=jwks_cache_ttl)

    def verify(self, token: str) -> VerifiedTokenClaims:
        try:
            signing_key = self._jwk_client.get_signing_key_from_jwt(token)
            payload = jwt.decode(
                token,
                signing_key.key,
                algorithms=["RS256", "ES256"],
                audience=self.audience,
                issuer=self.issuer,
                options={
                    "verify_signature": True,
                    "verify_exp": True,
                    "verify_aud": True,
                    "verify_iss": True,
                    "require": ["exp", "sub", "aud", "iss"],
                },
            )
        except jwt.ExpiredSignatureError as exc:
            raise AuthenticationError("Access token has expired.") from exc
        except jwt.InvalidTokenError as exc:
            raise AuthenticationError(f"Invalid access token: {exc}") from exc
        except Exception as exc:
            raise AuthenticationError(f"Token verification failed: {exc}") from exc

        try:
            user_id = uuid.UUID(str(payload["sub"]))
        except ValueError as exc:
            raise AuthenticationError("Token 'sub' claim is not a valid UUID.") from exc

        return VerifiedTokenClaims(
            user_id=user_id,
            email=payload.get("email"),
            role=payload.get("role"),
            raw_claims=payload,
        )
