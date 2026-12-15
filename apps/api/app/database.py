"""Database engine, session management and schema bootstrap."""
from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import settings

logger = logging.getLogger(__name__)

_connect_args = {"check_same_thread": False} if settings.sqlalchemy_url.startswith("sqlite") else {}
engine = create_engine(
    settings.sqlalchemy_url,
    pool_pre_ping=True,
    connect_args=_connect_args,
)

if settings.sqlalchemy_url.startswith("sqlite"):

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_connection, _record):  # pragma: no cover - driver hook
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, class_=Session)


class Base(DeclarativeBase):
    pass


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _widen_bigint_columns() -> None:
    """Widen identifiers that can exceed 32-bit integers.

    Telegram user ids are routinely larger than 2_147_483_647, so the columns must be
    BIGINT. `create_all` cannot alter existing tables, so patch older databases in place.
    """
    if engine.dialect.name != "postgresql":
        return
    statements = [
        "ALTER TABLE users ALTER COLUMN telegram_id TYPE BIGINT",
        "ALTER TABLE admins ALTER COLUMN telegram_id TYPE BIGINT",
    ]
    for statement in statements:
        try:
            with engine.begin() as conn:
                conn.exec_driver_sql(statement)
        except Exception as exc:  # table missing or already correct
            logger.debug("schema patch skipped (%s): %s", statement, exc)


def init_db() -> None:
    """Create tables and seed baseline reference data (idempotent)."""
    from . import models  # noqa: F401  (register mappers)
    from .seed import seed_all

    Base.metadata.create_all(bind=engine)
    _widen_bigint_columns()
    with session_scope() as db:
        seed_all(db)
    logger.info("database ready (%s)", engine.url.render_as_string(hide_password=True))
