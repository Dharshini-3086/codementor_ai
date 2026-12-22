"""SQLAlchemy database engine, session factory, and schema initialization."""

from __future__ import annotations

from typing import Generator, Optional

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from backend.config import settings


class Base(DeclarativeBase):
    """Declarative base for all CodeMentor AI ORM models."""


def _make_engine(database_url: str):
    connect_args = {}
    kwargs = {"pool_pre_ping": True, "future": True}
    if database_url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
    else:
        kwargs["pool_size"] = 5
        kwargs["max_overflow"] = 10
    return create_engine(database_url, connect_args=connect_args, **kwargs)


engine = _make_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def reconfigure_database(database_url: str) -> None:
    """Reconfigure engine and SessionLocal (used by test fixtures)."""
    global engine, SessionLocal
    engine = _make_engine(database_url)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency providing a scoped SQLAlchemy session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Create all tables if they do not exist."""
    from backend import models  # noqa: F401

    Base.metadata.create_all(bind=engine)


def check_db_connection() -> tuple[bool, str, Optional[str]]:
    """Return (connected, dialect_name, error_message)."""
    dialect = engine.dialect.name
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True, dialect, None
    except Exception as exc:  # pragma: no cover - runtime connectivity check
        return False, dialect, str(exc)
