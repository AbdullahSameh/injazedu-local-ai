"""Data model §5–§10: roles, memberships and settings, refused by the database."""

import pytest
from psycopg.errors import CheckViolation, ForeignKeyViolation, UniqueViolation
from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError

from tests.platform.conftest import add_user


def _tenant(conn: Connection, slug: str) -> int:
    return conn.scalar(
        text(
            "INSERT INTO tenants (slug, name, is_synthetic) "
            "VALUES (:s, 'Fixture', true) RETURNING id"
        ),
        {"s": slug},
    )


def _role(conn: Connection, tenant: int, template: str) -> int:
    return conn.scalar(
        text("SELECT id FROM tenant_roles WHERE tenant_id = :t AND template = :template"),
        {"t": tenant, "template": template},
    )


def _refused(
    conn: Connection,
    sql: str,
    reason: type[Exception],
    constraint: str | None = None,
    **params: object,
) -> None:
    with pytest.raises(DBAPIError) as error, conn.begin_nested():
        conn.execute(text(sql), params)
    assert isinstance(error.value.orig, reason), error.value
    if constraint:
        assert constraint in str(error.value.orig)


def test_role_names_are_unique_among_active_roles_in_any_case(migrator: Connection) -> None:
    tenant = _tenant(migrator, "role-names")
    insert = "INSERT INTO tenant_roles (tenant_id, name) VALUES (:t, :name)"
    migrator.execute(text(insert), {"t": tenant, "name": "Reviewer"})
    _refused(migrator, insert, UniqueViolation, "uq_role_name", t=tenant, name="reviewer")
    migrator.execute(
        text(
            "UPDATE tenant_roles SET archived_at = now() WHERE tenant_id = :t AND name = 'Reviewer'"
        ),
        {"t": tenant},
    )
    migrator.execute(text(insert), {"t": tenant, "name": "reviewer"})
    other = _tenant(migrator, "role-names-two")
    migrator.execute(text(insert), {"t": other, "name": "Reviewer"})


def test_starting_roles_are_kept_and_unique(migrator: Connection) -> None:
    tenant = _tenant(migrator, "starting-roles")
    _refused(
        migrator,
        "UPDATE tenant_roles SET archived_at = now() WHERE tenant_id = :t AND template = 'agent'",
        CheckViolation,
        "ck_starting_role_kept",
        t=tenant,
    )
    _refused(
        migrator,
        "INSERT INTO tenant_roles (tenant_id, template, name) VALUES (:t, 'admin', 'Second admin')",
        UniqueViolation,
        "uq_role_template",
        t=tenant,
    )
    _refused(
        migrator,
        "INSERT INTO tenant_roles (tenant_id, template, name) VALUES (:t, 'boss', 'Boss')",
        CheckViolation,
        t=tenant,
    )


@pytest.mark.parametrize("name", ["", "   ", " padded ", "x" * 61])
def test_a_role_name_is_trimmed_and_at_most_60(migrator: Connection, name: str) -> None:
    tenant = _tenant(migrator, "role-name-shape")
    _refused(
        migrator,
        "INSERT INTO tenant_roles (tenant_id, name) VALUES (:t, :name)",
        CheckViolation,
        t=tenant,
        name=name,
    )
    migrator.execute(
        text("INSERT INTO tenant_roles (tenant_id, name) VALUES (:t, :name)"),
        {"t": tenant, "name": "x" * 60},
    )


def test_another_organisations_role_is_refused_by_the_composite_key(migrator: Connection) -> None:
    mine, theirs = _tenant(migrator, "mine-org"), _tenant(migrator, "theirs-org")
    foreign_role = _role(migrator, theirs, "admin")
    _refused(
        migrator,
        """INSERT INTO tenant_role_capabilities (tenant_id, role_id, capability_key)
           VALUES (:t, :role, 'members.manage')""",
        ForeignKeyViolation,
        t=mine,
        role=foreign_role,
    )
    user = add_user(migrator, "stranger")
    _refused(
        migrator,
        "INSERT INTO tenant_memberships (tenant_id, user_id, role, role_id) "
        "VALUES (:t, :u, 'agent', :role)",
        ForeignKeyViolation,
        t=mine,
        u=user,
        role=foreign_role,
    )


def test_the_stored_role_follows_role_id(migrator: Connection) -> None:
    tenant = _tenant(migrator, "stored-role")
    custom = migrator.scalar(
        text("INSERT INTO tenant_roles (tenant_id, name) VALUES (:t, 'Reviewer') RETURNING id"),
        {"t": tenant},
    )
    expected = {
        _role(migrator, tenant, "owner"): "owner",
        _role(migrator, tenant, "admin"): "admin",
        _role(migrator, tenant, "agent"): "agent",
        _role(migrator, tenant, "telegram_moderator"): "agent",
        custom: "agent",
    }
    for role_id, stored in expected.items():
        for given in ("owner", "admin", "agent"):
            user = add_user(migrator, f"member{role_id}{given}")
            row = migrator.execute(
                text("""
                INSERT INTO tenant_memberships (tenant_id, user_id, role, role_id, status, ended_at)
                VALUES (:t, :u, :given, :role, 'ended', now()) RETURNING role
            """),
                {"t": tenant, "u": user, "given": given, "role": role_id},
            ).scalar_one()
            assert row == stored
    user = add_user(migrator, "changer")
    membership = migrator.scalar(
        text("""
        INSERT INTO tenant_memberships (tenant_id, user_id, role_id) VALUES (:t, :u, :role)
        RETURNING id
    """),
        {"t": tenant, "u": user, "role": custom},
    )
    migrator.execute(
        text("UPDATE tenant_memberships SET role = 'owner' WHERE id = :id"), {"id": membership}
    )
    assert (
        migrator.scalar(
            text("SELECT role FROM tenant_memberships WHERE id = :id"), {"id": membership}
        )
        == "agent"
    )
    migrator.execute(
        text("UPDATE tenant_memberships SET role_id = :role WHERE id = :id"),
        {"role": _role(migrator, tenant, "admin"), "id": membership},
    )
    assert (
        migrator.scalar(
            text("SELECT role FROM tenant_memberships WHERE id = :id"), {"id": membership}
        )
        == "admin"
    )


def test_a_second_active_owner_is_still_refused(migrator: Connection) -> None:
    tenant = _tenant(migrator, "one-owner")
    owner = _role(migrator, tenant, "owner")
    insert = "INSERT INTO tenant_memberships (tenant_id, user_id, role_id) VALUES (:t, :u, :role)"
    migrator.execute(
        text(insert), {"t": tenant, "u": add_user(migrator, "owner-one"), "role": owner}
    )
    _refused(
        migrator, insert, UniqueViolation, "uq_membership_one_owner",
        t=tenant, u=add_user(migrator, "owner-two"), role=owner,
    )  # fmt: skip


def test_security_levels_and_the_platform_row(migrator: Connection) -> None:
    tenant = _tenant(migrator, "levels-org")
    for column, value in (
        ("own_min_level", 4),
        ("own_min_level", 0),
        ("platform_min_level", 0),
        ("platform_min_level", 4),
    ):
        _refused(
            migrator,
            f"UPDATE tenant_security_settings SET {column} = :v WHERE tenant_id = :t",
            CheckViolation,
            t=tenant,
            v=value,
        )
    _refused(
        migrator,
        "UPDATE platform_security_settings SET super_admin_min_level = 0",
        CheckViolation,
    )
    _refused(migrator, "INSERT INTO platform_security_settings (id) VALUES (2)", CheckViolation)
    _refused(migrator, "INSERT INTO platform_security_settings (id) VALUES (1)", UniqueViolation)
    _refused(
        migrator,
        "INSERT INTO tenant_security_settings (tenant_id) VALUES (:t)",
        UniqueViolation,
        t=tenant,
    )


def test_mail_confirmation_is_whole_and_email_codes_need_it(migrator: Connection) -> None:
    _refused(
        migrator,
        "UPDATE platform_security_settings SET mail_confirmed_at = now()",
        CheckViolation,
        "ck_mail_confirmed",
    )
    _refused(
        migrator,
        "UPDATE platform_security_settings SET mail_settings_hmac = 'x'",
        CheckViolation,
        "ck_mail_confirmed",
    )
    _refused(
        migrator,
        "UPDATE platform_security_settings SET email_code_enabled = true",
        CheckViolation,
        "ck_email_code_tested",
    )
    migrator.execute(
        text("""
        UPDATE platform_security_settings
        SET mail_confirmed_at = now(), mail_settings_hmac = 'x', email_code_enabled = true
    """)
    )
