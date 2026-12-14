"""Fail closed before serving the Render staging API."""

import os
from urllib.parse import urlsplit

import uvicorn
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import make_url

from backend.app.core.config import get_settings
from backend.app.db.session import create_db_engine


def main() -> None:
    settings = get_settings()
    origins = [value.strip() for value in settings.palate_cors_origins.split(",")]
    origin = urlsplit(origins[0])
    if (len(origins) != 1 or origin.scheme != "https" or not origin.hostname
            or origin.path or origin.query or origin.fragment or origin.username or "*" in origins[0]):
        raise SystemExit("Configure one exact HTTPS frontend origin.")
    if (
        settings.palate_env != "production"
        or settings.palate_enable_dev_auth
        or settings.palate_storage_backend != "supabase"
        or not all((settings.database_url, settings.supabase_url, settings.supabase_project_ref,
                    settings.supabase_anon_key, settings.supabase_service_role_key,
                    settings.supabase_storage_bucket))
        or len(os.getenv("PALATE_STAGING_PROXY_TOKEN", "")) < 32
    ):
        raise SystemExit("Staging requires production auth, Supabase and a strong proxy token.")
    database = make_url(settings.database_url)
    sslmode = database.query.get("sslmode")
    has_root_cert = bool(database.query.get("sslrootcert") or os.getenv("PGSSLROOTCERT"))
    if has_root_cert and sslmode != "verify-full":
        raise SystemExit("Staging PostgreSQL must use sslmode=verify-full when sslrootcert is configured.")
    if sslmode not in {"require", "verify-ca", "verify-full"}:
        raise SystemExit("Staging PostgreSQL must use sslmode=require, verify-ca, or verify-full.")
    engine = create_db_engine(settings)
    try:
        expected = set(ScriptDirectory.from_config(Config("alembic.ini")).get_heads())
        with engine.connect() as connection:
            current = set(MigrationContext.configure(connection).get_current_heads())
    except Exception as exc:
        raise SystemExit(f"Staging database preflight failed ({type(exc).__name__}).") from None
    finally:
        engine.dispose()
    if current != expected:
        raise SystemExit("Staging database migration heads do not match this release.")
    uvicorn.run("backend.app.api.main:app", host="0.0.0.0", port=int(os.environ["PORT"]))


if __name__ == "__main__":
    main()
