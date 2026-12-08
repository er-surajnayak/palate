"""Idempotently enable Row-Level Security (RLS) on all public Palate tables in hosted Supabase."""

from __future__ import annotations

import os

from dotenv import dotenv_values
import psycopg


def main() -> None:
    cfg = dotenv_values(".env") if os.path.exists(".env") else {}
    db_url = os.getenv("HOSTED_DATABASE_URL") or cfg.get("HOSTED_DATABASE_URL", "")
    if not db_url:
        raise RuntimeError("HOSTED_DATABASE_URL is not configured.")
    pg_url = db_url.replace("postgresql+psycopg://", "postgresql://", 1)

    with psycopg.connect(pg_url, connect_timeout=15) as conn:
        tables = [
            row[0]
            for row in conn.execute(
                """
                SELECT c.relname
                FROM pg_class c
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = 'public' AND c.relkind = 'r'
                ORDER BY c.relname;
                """
            ).fetchall()
        ]
        if not tables:
            raise RuntimeError("No tables found in public schema.")

        for tbl in tables:
            conn.execute(f'ALTER TABLE public."{tbl}" ENABLE ROW LEVEL SECURITY;')
        conn.commit()

        rows = conn.execute(
            """
            SELECT c.relname, c.relrowsecurity
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'public' AND c.relkind = 'r'
            ORDER BY c.relname;
            """
        ).fetchall()
        for name, rls in rows:
            print(f"RLS {name}: {rls}")
            if not rls:
                raise RuntimeError(f"RLS failed to enable on {name}")


if __name__ == "__main__":
    main()
