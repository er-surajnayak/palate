"""Secure stdlib scrypt password hashing and idempotent chef account provisioning."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.db.models import Restaurant, RestaurantMembership, UserProfile

_SCRYPT_N = 16384
_SCRYPT_R = 8
_SCRYPT_P = 1
_DKLEN = 32


def hash_password(password: str) -> str:
    """Hash a plaintext password using scrypt with a unique 16-byte random salt."""
    if not password:
        raise ValueError("Password must not be empty.")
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


def provision_chef_account(
    session: Session,
    *,
    email: str,
    password: str,
    full_name: str = "Kitchen Chef",
    restaurant_ids: list[uuid.UUID] | None = None,
) -> UserProfile:
    """Idempotently create or update a dedicated chef user and assign chef memberships."""
    norm_email = email.strip().lower()
    profile = session.scalar(select(UserProfile).where(UserProfile.email == norm_email))
    pw_hash = hash_password(password)
    if profile is None:
        uid = uuid.uuid5(uuid.NAMESPACE_DNS, f"chef:{norm_email}")
        profile = UserProfile(
            id=uid,
            email=norm_email,
            full_name=full_name,
            password_hash=pw_hash,
            account_role="chef",
            is_active=True,
        )
        session.add(profile)
        session.flush()
    else:
        profile.password_hash = pw_hash
        profile.account_role = "chef"
        profile.is_active = True
        if full_name and not profile.full_name:
            profile.full_name = full_name
        session.flush()

    if restaurant_ids is None:
        target_ids = list(
            session.scalars(select(Restaurant.id).where(Restaurant.status == "active")).all()
        )
    else:
        target_ids = restaurant_ids

    for rest_id in target_ids:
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
