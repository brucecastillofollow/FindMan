from __future__ import annotations

import os

from sqlmodel import Session, SQLModel, create_engine


def _database_url() -> str:
    db_path = os.getenv("FINDMAN_DB_PATH", "findman.db")
    return f"sqlite:///{db_path}"


engine = create_engine(
    _database_url(),
    echo=False,
    connect_args={"check_same_thread": False},
)


def init_db() -> None:
    SQLModel.metadata.create_all(engine)


def session_scope() -> Session:
    return Session(engine)
