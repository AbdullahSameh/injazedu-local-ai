"""D-PF-60, D-PF-81: a test-only permission for PHP, held by every Admin role. And the public halves
of the two test keys (PF-M4b), because the panel's login may read keys and not add one."""

import os

from app.infrastructure.test_safety import check_test_database_url
from sqlalchemy import create_engine, text

from tests.support.channel_rows import TEST_READERS, TestKey, add_key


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
                INSERT INTO tenant_role_capabilities (tenant_id, role_id, capability_key)
                SELECT r.tenant_id, r.id, 'test_probe.use'
                FROM tenant_roles r WHERE r.template = 'admin'
                ON CONFLICT (tenant_id, role_id, capability_key) DO NOTHING
            """)
            )
            for reader in TEST_READERS:
                add_key(conn, TestKey(reader))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
