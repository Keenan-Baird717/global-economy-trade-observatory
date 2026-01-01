from __future__ import annotations

from contextlib import contextmanager

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from pipelines.config import Settings


def make_engine(settings: Settings) -> Engine:
    return create_engine(settings.sqlalchemy_url, pool_pre_ping=True)


@contextmanager
def db_conn(engine: Engine):
    with engine.begin() as conn:
        yield conn


def ensure_schemas(engine: Engine) -> None:
    """
    Compose init already creates schemas, but this keeps local/dev runs safe
    when hitting an existing Postgres without the init SQL.
    """
    stmts = [
        "create schema if not exists raw",
        "create schema if not exists staging",
        "create schema if not exists marts",
    ]
    with engine.begin() as conn:
        for s in stmts:
            conn.execute(text(s))


