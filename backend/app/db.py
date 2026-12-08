"""SQLite engine, session dependency, table creation and reference-data seeding."""

from collections.abc import Iterator

from sqlalchemy import inspect, text
from sqlmodel import Session, SQLModel, create_engine

from . import models  # noqa: F401  (registers the tables)
from .config import DATABASE_URL
from .util import load_data

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args)


def get_session() -> Iterator[Session]:
    """FastAPI dependency: one session per request."""
    with Session(engine) as session:
        yield session


def seed_stations(session: Session) -> None:
    """Insert stations from stations.json if they are not in the DB yet."""
    for s in load_data("stations.json")["stations"]:
        if session.get(models.Station, s["code"]) is None:
            session.add(models.Station(**s, simulated=True))
    session.commit()


def add_missing_event_columns() -> None:
    """create_all() never alters an existing table: add the approval columns to an older sismo.db."""
    with engine.begin() as conn:
        have = {c["name"] for c in inspect(conn).get_columns("event")}
        for name, sql_type in (("approved_by", "VARCHAR"), ("approved_ms", "BIGINT"), ("alert_sms", "VARCHAR")):
            if name not in have:
                conn.execute(text(f"ALTER TABLE event ADD COLUMN {name} {sql_type}"))


def init_db() -> None:
    """Create all tables and seed reference stations."""
    SQLModel.metadata.create_all(engine)
    add_missing_event_columns()
    with Session(engine) as session:
        seed_stations(session)


def reset_db() -> None:
    """Drop every table, recreate them and reseed. Used by /api/demo/reset."""
    SQLModel.metadata.drop_all(engine)
    init_db()
