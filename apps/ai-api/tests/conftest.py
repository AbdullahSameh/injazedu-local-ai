"""Session-wide safety net: no test may run against a non-test database (Principle II)."""

from __future__ import annotations

import os

import pytest
from app.infrastructure.test_safety import check_test_database_url


@pytest.fixture(scope="session", autouse=True)
def _test_database_guard() -> None:
    test_database_url = os.environ.get("TEST_DATABASE_URL")
    database_url = os.environ.get("DATABASE_URL")

    reason = check_test_database_url(test_database_url, database_url)
    if reason is not None:
        pytest.exit(f"Refusing to run: unsafe TEST_DATABASE_URL — {reason}", returncode=1)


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
