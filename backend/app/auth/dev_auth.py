"""Isolated development-only RS256 authentication fixture (disabled outside PALATE_ENV=local)."""

from __future__ import annotations

import time
import uuid

from cryptography.hazmat.primitives.asymmetric import rsa
import jwt

from backend.app.auth.jwt_verifier import AuthenticationError, VerifiedTokenClaims


class DevAuthManager:
    """Issues and verifies ephemeral RS256 JWTs for local development & Playwright E2E only."""

    ISSUER = "https://dev.palate.local/auth/v1"
    AUDIENCE = "authenticated"

    def __init__(self) -> None:
        self._private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self._public_key = self._private_key.public_key()

    def issue_token(self, *, email: str, full_name: str | None = None, user_id: uuid.UUID | None = None) -> dict:
        uid = user_id or uuid.uuid5(uuid.NAMESPACE_DNS, email.lower().strip())
        now = int(time.time())
        payload = {
            "sub": str(uid),
            "email": email,
            "aud": self.AUDIENCE,
            "iss": self.ISSUER,
            "iat": now,
            "exp": now + 86400,
            "user_metadata": {"full_name": full_name} if full_name else {},
        }
        access_token = jwt.encode(payload, self._private_key, algorithm="RS256")
        return {
            "access_token": access_token,
            "refresh_token": f"dev-refresh-{uid}",
            "token_type": "bearer",
            "expires_in": 86400,
            "user": {"id": str(uid), "email": email, "full_name": full_name},
            "dev_mode": True,
        }

    def verify(self, token: str) -> VerifiedTokenClaims:
        try:
            payload = jwt.decode(
                token,
                self._public_key,
                algorithms=["RS256"],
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
            raise AuthenticationError("Development token expired.") from exc
        except jwt.InvalidTokenError as exc:
            raise AuthenticationError(f"Invalid development token: {exc}") from exc

        return VerifiedTokenClaims(
            user_id=uuid.UUID(payload["sub"]),
            email=payload.get("email"),
            role=payload.get("role"),
            raw_claims=payload,
        )
