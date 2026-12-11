"""Engine, SQLite PRAGMAs, session factory and schema creation from the Phase 2 DDL."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

log = logging.getLogger(__name__)
SCHEMA_SQL = Path(__file__).with_name("schema.sql")


class Base(DeclarativeBase):
    """Declarative base. Tables are created from ``schema.sql`` (all CHECKs), not create_all."""


def make_engine(url: str) -> Engine:
    """Create an engine and apply foreign_keys / WAL / busy_timeout on every connection."""
    if url.startswith("sqlite:///"):
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 5})

    @event.listens_for(engine, "connect")
    def _pragmas(dbapi_conn, _):  # noqa: ANN001
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys = ON")
        cur.execute("PRAGMA journal_mode = WAL")
        cur.execute("PRAGMA busy_timeout = 5000")
        cur.close()

    return engine


def init_schema(engine: Engine) -> None:
    """Apply the 3NF DDL once (idempotent: skipped if ``users`` already exists)."""
    if inspect(engine).has_table("users"):
        migrate(engine)
        return
    raw = engine.raw_connection()
    try:
        raw.executescript(SCHEMA_SQL.read_text(encoding="utf-8"))
        raw.commit()
    finally:
        raw.close()
    log.info("schema_created")


def migrate(engine: Engine) -> None:
    """Additive, idempotent migrations for databases created by earlier phases."""
    cols = {c["name"] for c in inspect(engine).get_columns("reference_routines")}
    if "description" not in cols:  # Phase 3C
        with engine.begin() as c:
            c.execute(text("ALTER TABLE reference_routines ADD COLUMN description TEXT "
                           "CHECK (description IS NULL OR length(description) <= 1000)"))
        log.info("migrated_add_routine_description")


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Session factory bound to ``engine``."""
    return sessionmaker(bind=engine, expire_on_commit=False)


def sqlite_version(engine: Engine) -> str:
    """Return the SQLite library version (reported by /health/ready)."""
    with engine.connect() as c:
        return c.execute(text("select sqlite_version()")).scalar_one()


def session_scope(factory: sessionmaker[Session]) -> Iterator[Session]:
    """FastAPI dependency body: yield a session and always close it."""
    db = factory()
    try:
        yield db
    finally:
        db.close()
