"""DE-M1a revision 0018: up over real-shaped data, down to 0017, up again, and never down over
people's labels (FR-1126, FR-1127, FR-1129, SC-1113; data-model §7 and §10)."""

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.exc import DBAPIError

from tests.integration.test_migrations import _empty_schema as _empty_schema
from tests.integration.test_migrations import test_url as test_url
from tests.platform.conftest import add_user
from tests.platform.labelling_rows import LABEL, SAMPLE, insert, ready_round
from tests.platform.test_migration_0016 import _signature

NEW = ("label_rounds.manage", "labels.create")
TABLES = ("label_rounds", "label_strata", "label_samples", "decision_labels")


def _roles_with(conn: Connection, key: str) -> list[tuple[str, str]]:
    return [
        (row.slug, row.name)
        for row in conn.execute(
            text("""
            SELECT t.slug, r.name FROM tenant_role_capabilities g
            JOIN tenant_roles r ON r.tenant_id = g.tenant_id AND r.id = g.role_id
            JOIN tenants t ON t.id = g.tenant_id
            WHERE g.capability_key = :key ORDER BY t.id, r.name
            """),
            {"key": key},
        )
    ]


def _held(conn: Connection, user: int) -> set[str]:
    return set(
        conn.scalars(
            text("""
            SELECT capability_key FROM tenant_member_capabilities
            WHERE tenant_id = 1 AND user_id = :user AND capability_key = ANY (:keys)
            """),
            {"user": user, "keys": list(NEW)},
        )
    )


def _features(conn: Connection) -> list[tuple]:
    return [
        tuple(row)
        for row in conn.execute(
            text("""
            SELECT f.key, f.label, f.enabled, f.registered_by, f.sort_order, t.tenant_id, t.enabled
            FROM features f LEFT JOIN tenant_features t ON t.feature_key = f.key ORDER BY 5, 6
            """)
        )
    ]


def test_up_down_and_up_again(test_url: str, migration_config: Config) -> None:
    engine = create_engine(test_url)
    try:
        command.upgrade(migration_config, "0017")
        with engine.connect() as conn:
            fresh_0017 = (_signature(conn), _features(conn))

        with engine.begin() as conn:
            user = {name: add_user(conn, name) for name in ("owner", "admin", "agent", "super")}
            conn.execute(
                text("UPDATE users SET is_super_admin = true WHERE id = :id"), {"id": user["super"]}
            )
            conn.scalar(text("SELECT create_tenant('second', 'Second', p_synthetic => true)"))
            for template in ("owner", "admin", "agent"):
                conn.execute(
                    text("""
                    INSERT INTO tenant_memberships (tenant_id, user_id, role_id, status)
                    SELECT 1, :user, id, 'active' FROM tenant_roles
                    WHERE tenant_id = 1 AND template = :template
                    """),
                    {"user": user[template], "template": template},
                )
            custom = conn.scalar(
                text(
                    "INSERT INTO tenant_roles (tenant_id, name) VALUES (1, 'Reviewer') RETURNING id"
                )
            )
            # The organisation took a permission from its Admin role. 0018 must not give it back.
            conn.execute(
                text("""
                DELETE FROM tenant_role_capabilities g USING tenant_roles r
                WHERE r.tenant_id = g.tenant_id AND r.id = g.role_id AND r.template = 'admin'
                  AND g.tenant_id = 1 AND g.capability_key = 'alerts.view'
                """)
            )

        command.upgrade(migration_config, "0018")
        with engine.connect() as conn:
            for key in NEW:
                assert _roles_with(conn, key) == [("injazedu", "Admin"), ("second", "Admin")]
            assert _roles_with(conn, "alerts.view") == [
                ("injazedu", "Telegram moderator"),
                ("second", "Admin"),
                ("second", "Telegram moderator"),
            ]
            everything = set(NEW)
            assert {name: _held(conn, id_) for name, id_ in user.items()} == {
                "owner": everything,
                "admin": everything,
                "agent": set(),
                "super": everything,
            }
            # FR-1127: on for the system and for InjazEdu, and offered to nobody else.
            assert _features(conn)[-1] == (
                "labelling", "Labelling", True, "DE-M1a", 20, 1, True,
            )  # fmt: skip
            assert conn.scalar(text("SELECT count(*) FROM features")) == 2

        with engine.begin() as conn:
            conn.scalar(text("SELECT create_tenant('third', 'Third', p_synthetic => true)"))
            for key in NEW:
                assert _roles_with(conn, key)[-1] == ("third", "Admin")
            conn.execute(
                text("""
                INSERT INTO tenant_role_capabilities (tenant_id, role_id, capability_key)
                VALUES (1, :role, 'labels.create')
                """),
                {"role": custom},
            )
            # A drawn round without a label holds nobody's work.
            _, stratum = ready_round(conn, user["admin"])
            insert(conn, "label_samples", SAMPLE, round_id=_, stratum_id=stratum)

        command.downgrade(migration_config, "0017")
        with engine.connect() as conn:
            assert (_signature(conn), _features(conn)) == fresh_0017
            assert _roles_with(conn, "labels.create") == []

        command.upgrade(migration_config, "0018")
        with engine.connect() as conn:
            for key in NEW:
                assert [slug for slug, _ in _roles_with(conn, key)] == [
                    "injazedu",
                    "second",
                    "third",
                ]
            for table in TABLES:
                assert conn.scalar(text(f"SELECT count(*) FROM {table}")) == 0
    finally:
        engine.dispose()


def test_labels_keep_the_revision_in_place(test_url: str, migration_config: Config) -> None:
    """EC-13: one label is enough, and a refused downgrade changes nothing."""
    engine = create_engine(test_url)
    try:
        command.upgrade(migration_config, "0018")
        with engine.begin() as conn:
            user = add_user(conn, "labeller")
            round_id, stratum = ready_round(conn, user)
            sample = insert(conn, "label_samples", SAMPLE, round_id=round_id, stratum_id=stratum)
            insert(conn, "decision_labels", LABEL, sample_id=sample, labeller_user_id=user)
        with engine.connect() as conn:
            before = (_signature(conn), _features(conn))

        with pytest.raises(DBAPIError, match="labels_exist:"):
            command.downgrade(migration_config, "0017")

        with engine.connect() as conn:
            assert conn.scalar(text("SELECT version_num FROM alembic_version")) == "0018"
            assert (_signature(conn), _features(conn)) == before
            assert conn.scalar(text("SELECT count(*) FROM decision_labels")) == 1
        with engine.begin() as conn:
            for table in reversed(TABLES):
                conn.execute(text(f"DELETE FROM {table}"))
    finally:
        engine.dispose()
