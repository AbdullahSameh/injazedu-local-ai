"""PF-M3. Real logins on the guarded test database, each rolled back on close."""

import os
from collections.abc import Iterator

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.engine import make_url

from tests.retention.conftest import migration_config as migration_config


@pytest.fixture
def at_head(migration_config: Config) -> None:
    command.upgrade(migration_config, "head")


def _connection(role: str) -> Iterator[Connection]:
    url = make_url(os.environ["TEST_DATABASE_URL"])
    if role != "ai_migrator":
        url = url.set(username=role, password=os.environ[f"{role.upper()}_PASSWORD"])
    engine = create_engine(url)
    try:
        with engine.connect() as conn:
            assert conn.execute(text("SELECT session_user, current_user")).one() == (role, role)
            yield conn
    finally:
        engine.dispose()


@pytest.fixture
def migrator(at_head: None) -> Iterator[Connection]:
    yield from _connection("ai_migrator")


@pytest.fixture
def app_conn(at_head: None) -> Iterator[Connection]:
    yield from _connection("ai_app")


@pytest.fixture
def control_conn(at_head: None) -> Iterator[Connection]:
    yield from _connection("ai_control")


@pytest.fixture
def ingress_conn(at_head: None) -> Iterator[Connection]:
    yield from _connection("ai_ingress")


def add_user(conn: Connection, name: str) -> int:
    return conn.execute(
        text("""
            INSERT INTO users (name, email, password) VALUES (:name, :email, 'x') RETURNING id
        """),
        {"name": name, "email": f"{name}@example.test"},
    ).scalar_one()
