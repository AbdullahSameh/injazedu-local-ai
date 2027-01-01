"""FR-907, FR-914, FR-915, SC-907, D-PF-63, D-PF-67: the rules hold on every route."""

import pytest
from psycopg.errors import CheckViolation, InvalidParameterValue
from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError

RESERVED = [
    "alert-rules", "alerts", "classification-accuracy", "incidents", "live-attention-queue",
    "locale", "login", "logout", "model-profiles", "moderators", "multi-factor-authentication",
    "my-sign-in-security", "possible-violations", "telegram-chats", "users",
    "admin", "api", "audit", "channels", "features", "health", "home", "inbox", "knowledge",
    "labelling", "livewire", "members", "organisations", "permissions", "platform", "roles",
    "security", "settings", "system-security", "teams",
]  # fmt: skip

INSERT_REAL = "INSERT INTO tenants (slug, name) VALUES ('real-org', 'Real')"
INSERT_SYNTHETIC = text("""
    INSERT INTO tenants (slug, name, default_locale, timezone, is_synthetic)
    VALUES (:slug, 'Fixture', 'en', 'UTC', true) RETURNING id
""")


def _refused(conn: Connection, sql: str, message: str | None = None) -> DBAPIError:
    with pytest.raises(DBAPIError, match=message) as error, conn.begin_nested():
        conn.execute(text(sql))
    return error.value


@pytest.fixture(params=["migrator", "control_conn"])
def either(request: pytest.FixtureRequest) -> Connection:
    return request.getfixturevalue(request.param)


def test_a_real_organisation_is_refused_on_every_route(either: Connection) -> None:
    error = _refused(either, INSERT_REAL, "tenant_rls_missing:")
    for name in ("tenant_memberships", "tenant_roles", "tenant_role_capabilities", "audit_events"):
        assert name in str(error.orig)
    listed = str(error.orig).split("tenant_rls_missing:")[1].splitlines()[0]
    names = {name.strip() for name in listed.split(",")}
    assert not names & {"features", "platform_security_settings", "tenants", "users"}


def test_create_tenant_refuses_a_real_one_and_a_synthetic_one_becomes_real_never(
    migrator: Connection,
) -> None:
    _refused(migrator, "SELECT create_tenant('real-two', 'Real')", "tenant_rls_missing:")
    tenant = migrator.scalar(INSERT_SYNTHETIC, {"slug": "turned-real"})
    error = _refused(
        migrator,
        f"UPDATE tenants SET is_synthetic = false WHERE id = {tenant}",
        "tenant_rls_missing:",
    )
    assert "tenant_roles" in str(error.orig)
    migrator.execute(text(f"UPDATE tenants SET status = 'suspended' WHERE id = {tenant}"))


def test_a_synthetic_organisation_is_complete_whoever_inserts_it(
    without_php_tenant: None, either: Connection
) -> None:
    tenant = either.scalar(INSERT_SYNTHETIC, {"slug": "complete-org"})
    params = {"tenant": tenant}
    assert either.execute(
        text("SELECT template, name FROM tenant_roles WHERE tenant_id = :tenant ORDER BY template"),
        params,
    ).all() == [
        ("admin", "Admin"),
        ("agent", "Agent"),
        ("owner", "Owner"),
        ("telegram_moderator", "Telegram moderator"),
    ]
    defaults = either.execute(
        text("""
        SELECT role, count(*) FROM capability_roles WHERE default_granted GROUP BY role ORDER BY 1
    """)
    ).all()
    # Amended by PF-M3.2 (2026-12-24), FR-1023: the Admin role also starts with `audit.view`.
    # Amended by DE-M1a (2026-12-25), FR-1126: and with the two labelling permissions, 24 in all.
    # Amended by PF-M4b (2026-12-28), FR-1437: and with `channels.manage`.
    # Amended by CM-M3 (2027-01-01), FR-1650: and with the inbox's six. Two are the Agent's.
    started = [("admin", 31), ("agent", 2), ("telegram_moderator", 9)]
    assert defaults == started
    assert either.execute(
        text("""
        SELECT r.template, count(*) FROM tenant_role_capabilities g
        JOIN tenant_roles r ON r.tenant_id = g.tenant_id AND r.id = g.role_id
        WHERE g.tenant_id = :tenant GROUP BY r.template ORDER BY 1
    """),
        params,
    ).all() == started
    assert either.execute(
        text("""
        SELECT platform_min_level, own_min_level FROM tenant_security_settings
        WHERE tenant_id = :tenant
    """),
        params,
    ).all() == [(2, None)]
    assert not either.scalar(
        text("SELECT count(*) FROM tenant_memberships WHERE tenant_id = :tenant"), params
    )
    assert not either.scalar(
        text("SELECT count(*) FROM tenant_features WHERE tenant_id = :tenant"), params
    )


def test_create_tenant_gives_roles_settings_and_one_audit_event(migrator: Connection) -> None:
    tenant = migrator.scalar(
        text("SELECT create_tenant('via-function', 'Fixture', 'en', 'UTC', true)")
    )
    params = {"tenant": tenant}
    assert (
        migrator.scalar(text("SELECT count(*) FROM tenant_roles WHERE tenant_id = :tenant"), params)
        == 4
    )
    assert (
        migrator.scalar(
            text("SELECT count(*) FROM tenant_security_settings WHERE tenant_id = :tenant"), params
        )
        == 1
    )
    assert (
        migrator.scalar(text("SELECT count(*) FROM audit_events WHERE tenant_id = :tenant"), params)
        == 1
    )


@pytest.mark.parametrize("operation", ["insert", "update"])
def test_an_unknown_time_zone_is_refused(either: Connection, operation: str) -> None:
    if operation == "insert":
        error = _refused(
            either,
            "INSERT INTO tenants (slug, name, timezone, is_synthetic) "
            "VALUES ('bad-zone', 'x', 'Unknown/Zone', true)",
        )
    else:
        tenant = either.scalar(INSERT_SYNTHETIC, {"slug": "zone-change"})
        error = _refused(
            either, f"UPDATE tenants SET timezone = 'Unknown/Zone' WHERE id = {tenant}"
        )
    assert isinstance(error.orig, InvalidParameterValue)


def test_reserved_names_are_exactly_the_list_and_each_is_refused(migrator: Connection) -> None:
    assert len(RESERVED) == len(set(RESERVED)) == 35
    for slug in RESERVED:
        error = _refused(
            migrator,
            f"INSERT INTO tenants (slug, name, is_synthetic) VALUES ('{slug}', 'x', true)",
        )
        assert isinstance(error.orig, CheckViolation), slug
        assert "ck_tenant_slug_reserved" in str(error.orig), slug
    tenant = migrator.scalar(INSERT_SYNTHETIC, {"slug": "reserved-not"})
    assert tenant
