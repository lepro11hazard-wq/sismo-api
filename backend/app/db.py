"""SQLite engine, session dependency, table creation and reference-data seeding."""

from collections.abc import Iterator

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


def init_db() -> None:
    """Create all tables and seed reference stations."""
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        seed_stations(session)


def reset_db() -> None:
    """Drop every table, recreate them and reseed. Used by /api/demo/reset."""
    SQLModel.metadata.drop_all(engine)
    init_db()
