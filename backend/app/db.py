from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session

from .config import get_settings


class Base(DeclarativeBase):
    pass


@lru_cache
def get_engine() -> Engine:
    url = get_settings().database_url
    is_sqlite = url.startswith("sqlite")
    engine = create_engine(
        url,
        pool_pre_ping=True,
        connect_args={"check_same_thread": False} if is_sqlite else {},
    )
    if is_sqlite:  # SQLite ignores foreign keys unless asked
        @event.listens_for(engine, "connect")
        def _enable_foreign_keys(conn, _record):
            conn.execute("PRAGMA foreign_keys=ON")
    return engine


def get_db() -> Iterator[Session]:
    with Session(get_engine()) as session:
        yield session
