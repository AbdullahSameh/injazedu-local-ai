"""D-PF-60: give PHP a grantable agent pair on the test database only."""

import os

from app.infrastructure.test_safety import check_test_database_url
from sqlalchemy import create_engine, text


def main() -> None:
    url = os.environ.get("MIGRATOR_DATABASE_URL")
    if not url or check_test_database_url(url, os.environ.get("DATABASE_URL")) is not None:
        raise SystemExit("Refusing PHP seed: expected a local _test MIGRATOR_DATABASE_URL.")

    engine = create_engine(url)
    try:
        with engine.begin() as conn:
            conn.execute(
                text("""
                INSERT INTO capabilities (key, label, is_governance, registered_by, sort_order)
                VALUES ('test_probe.use', 'Test probe', false, 'test-seed', 999)
                ON CONFLICT (key) DO NOTHING
            """)
            )
            conn.execute(
                text("""
                INSERT INTO capability_roles (capability_key, role, default_granted)
                VALUES ('test_probe.use', 'admin', true), ('test_probe.use', 'agent', false)
                ON CONFLICT (capability_key, role) DO NOTHING
            """)
            )
            conn.execute(
                text("""
                INSERT INTO tenant_role_permissions (tenant_id, capability_key, role, granted)
                SELECT t.id, r.capability_key, r.role, r.default_granted
                FROM tenants t CROSS JOIN capability_roles r
                WHERE r.capability_key = 'test_probe.use'
                ON CONFLICT (tenant_id, capability_key, role) DO NOTHING
            """)
            )
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
