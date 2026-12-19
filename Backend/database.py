"""
Database configuration for ClaimSync (PostgreSQL 19 + SQLAlchemy + psycopg v3).

Important:
- Reads DATABASE_URL from Backend/.env only (no hardcoded credentials).
- Uses lazy engine creation so importing this module does NOT open a live
  PostgreSQL connection. That makes offline testing and DDL compilation safe.
"""

from __future__ import annotations

import os
from collections.abc import Generator
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

# Always load Backend/.env relative to this file, regardless of cwd.
ENV_PATH = Path(__file__).resolve().parent / ".env"
load_dotenv(dotenv_path=ENV_PATH)


class Base(DeclarativeBase):
    """Base class for all ClaimSync SQLAlchemy ORM models."""


_engine: Engine | None = None
_SessionLocal: sessionmaker[Session] | None = None


def get_database_url() -> str:
    """
    Read DATABASE_URL from environment variables (loaded from Backend/.env).

    Raises a clear RuntimeError if DATABASE_URL is missing or blank so the app
    never falls back to hardcoded credentials.
    """
    database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url:
        raise RuntimeError(
            "DATABASE_URL is not set. Copy Backend/.env.example to Backend/.env "
            "and configure your PostgreSQL URL using the format:\n"
            "postgresql+psycopg://USERNAME:PASSWORD@HOST:PORT/DATABASE_NAME"
        )
    if not database_url.startswith("postgresql+psycopg://"):
        raise ValueError(
            "DATABASE_URL must use the 'postgresql+psycopg://' driver prefix "
            "for PostgreSQL + psycopg v3."
        )
    return database_url


def create_postgres_engine(database_url: str, *, echo: bool | None = None) -> Engine:
    """
    Build a SQLAlchemy Engine configured for PostgreSQL + psycopg v3.

    Note: create_engine() does not connect immediately; a connection is opened
    only when a query or engine.connect() is executed.
    """
    if echo is None:
        echo = os.getenv("SQL_ECHO", "false").strip().lower() == "true"

    return create_engine(
        database_url,
        echo=echo,
        future=True,
        pool_pre_ping=True,   # Checks stale connections before reusing them
        pool_recycle=3600,    # Recycles connections periodically
    )


def get_engine() -> Engine:
    """Return the shared SQLAlchemy engine, creating it on first use."""
    global _engine
    if _engine is None:
        _engine = create_postgres_engine(get_database_url())
    return _engine


def get_session_local() -> sessionmaker[Session]:
    """Return the shared session factory, creating it on first use."""
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(
            bind=get_engine(),
            autoflush=False,
            autocommit=False,
            expire_on_commit=False,
        )
    return _SessionLocal


def get_db() -> Generator[Session, None, None]:
    """
    FastAPI dependency that yields a database session per request and always
    closes it when the request finishes.
    """
    session_factory = get_session_local()
    db = session_factory()
    try:
        yield db
    finally:
        db.close()
