"""Auth package exports."""

from backend.app.auth.dependencies import (
    AuthenticatedUser,
    RestaurantAccessContext,
    RestaurantRole,
    get_current_user,
    get_db_session,
    require_restaurant_role,
)
from backend.app.auth.jwt_verifier import (
    AuthenticationError,
    SupabaseJWKSValidator,
    TokenVerifier,
    VerifiedTokenClaims,
)
from backend.app.auth.supabase_auth_client import (
    AuthClientError,
    AuthProviderClient,
    SupabaseAuthClient,
)

__all__ = [
    "AuthClientError",
    "AuthProviderClient",
    "AuthenticatedUser",
    "AuthenticationError",
    "RestaurantAccessContext",
    "RestaurantRole",
    "SupabaseAuthClient",
    "SupabaseJWKSValidator",
    "TokenVerifier",
    "VerifiedTokenClaims",
    "get_current_user",
    "get_db_session",
    "require_restaurant_role",
]
