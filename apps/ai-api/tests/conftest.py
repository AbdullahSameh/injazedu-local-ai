"""Session-wide safety nets: no test may run against a non-test database (Principle II), and
none may reach another computer (CM-M2, FR-1559)."""

from __future__ import annotations

import logging
import os
from collections.abc import Iterator

import pytest
from app.infrastructure.test_safety import check_test_database_url, check_test_redis_url

from tests.support import no_network, redis_db, worker

worker.take_own_postgres()
no_network.install()
redis_db.install()


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        item.add_marker(pytest.mark.xdist_group(worker.part(item.path)))


@pytest.fixture(autouse=True)
def _nobody_else_is_called() -> Iterator[None]:
    yield from no_network.watched()


@pytest.fixture(autouse=True)
def _every_logger_speaks() -> None:
    """Alembic's fileConfig turns all loggers off. Then "nothing was logged" would prove nothing."""
    for each in list(logging.root.manager.loggerDict.values()):
        if isinstance(each, logging.Logger):
            each.disabled = False


@pytest.fixture(scope="session", autouse=True)
def _test_database_guard() -> None:
    test_database_url = os.environ.get("TEST_DATABASE_URL")
    database_url = os.environ.get("DATABASE_URL")

    reason = check_test_database_url(test_database_url, database_url)
    if reason is not None:
        pytest.exit(f"Refusing to run: unsafe TEST_DATABASE_URL — {reason}", returncode=1)

    reason = check_test_redis_url(redis_db.REDIS_URL)
    if reason is not None:
        pytest.exit(f"Refusing to run: unsafe REDIS_URL — {reason}", returncode=1)
    redis_db.empty()


@pytest.fixture(scope="session", autouse=True)
def _without_php_tools(_test_database_guard: None) -> None:
    """CM-M2: check.sh leaves two functions for PHP's tests behind (`tests/support/php_seed.py`)."""
    from sqlalchemy import create_engine, text
    from sqlalchemy.exc import OperationalError

    from tests.support.php_seed import DROP_TOOLS

    engine = create_engine(os.environ["TEST_DATABASE_URL"])
    try:
        with engine.begin() as conn:
            conn.execute(text(DROP_TOOLS))
    except OperationalError:
        pass  # Without a database only the tests that need none can run.
    finally:
        engine.dispose()


@pytest.fixture(scope="session")
def without_php_tenant(_test_database_guard: None) -> None:
    """Restore the revision's tenants and catalogue after check.sh's PHP seed (D-PF-60)."""
    from sqlalchemy import create_engine, text

    engine = create_engine(os.environ["TEST_DATABASE_URL"])
    try:
        with engine.begin() as conn:
            if not conn.scalar(text("SELECT to_regclass('public.tenants')")):
                return
            for table in (
                "tenant_role_capabilities",
                "tenant_role_permissions",
                "capability_roles",
            ):
                conn.execute(text(f"DELETE FROM {table} WHERE capability_key = 'test_probe.use'"))
            conn.execute(text("DELETE FROM capabilities WHERE key = 'test_probe.use'"))
            tenants = conn.scalars(
                text("""
                    SELECT id FROM tenants WHERE slug IN ('leakage-two', 'leakage-suspended')
                      AND is_synthetic AND id <> 1
                """)
            )
            for tenant in tenants:
                for table in (
                    "audit_events",
                    "tenant_role_permissions",
                    "tenant_memberships",
                    "tenant_role_capabilities",
                    "tenant_roles",
                    "tenant_features",
                    "tenant_security_settings",
                ):
                    conn.execute(text(f"DELETE FROM {table} WHERE tenant_id = :id"), {"id": tenant})
                conn.execute(text("DELETE FROM tenants WHERE id = :id"), {"id": tenant})
    finally:
        engine.dispose()
