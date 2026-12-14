"""Database engine, session factory, and declarative base for Palate."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from backend.app.core.config import Settings, get_settings


class Base(DeclarativeBase):
    """SQLAlchemy 2.0 Declarative Base."""


def create_db_engine(settings: Settings | None = None) -> Engine:
    """Create a provider-independent PostgreSQL (Psycopg 3) SQLAlchemy engine."""
    cfg = settings or get_settings()
    if not cfg.database_url:
        raise ValueError(
            "DATABASE_URL is not configured. Set DATABASE_URL in .env or the environment."
        )
    return create_engine(
        cfg.database_url,
        echo=cfg.database_echo,
        hide_parameters=True,
        pool_size=cfg.database_pool_size,
        max_overflow=cfg.database_max_overflow,
        pool_pre_ping=True,
    )


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Return a configured sessionmaker bound to the given engine."""
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@contextmanager
def session_scope(factory: sessionmaker[Session]) -> Iterator[Session]:
    """Transactional session scope with automatic commit/rollback."""
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
