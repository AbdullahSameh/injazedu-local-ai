"""Run the moderation tests with PF-M3.1's feature switches off, when asked (T960, FR-932, N1).

`tests/platform/test_moderation_ignores_access.py` starts a pytest run of three moderation
modules with `MODERATION_FEATURES_OFF=1`. The switches are then off for the system and for every
organisation for the whole run, and the earlier values are put back at its end. Without the
variable this file does nothing.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from typing import Any

import pytest
from sqlalchemy import Engine, create_engine, text


@pytest.fixture(scope="session", autouse=True)
def _features_off_when_asked(_test_database_guard: None) -> Iterator[None]:
    if os.environ.get("MODERATION_FEATURES_OFF") != "1":
        yield
        return
    engine = create_engine(os.environ["TEST_DATABASE_URL"])
    with engine.begin() as conn:
        features = conn.execute(text("SELECT key, enabled FROM features")).all()
        tenant_features = conn.execute(
            text("SELECT tenant_id, feature_key, enabled FROM tenant_features")
        ).all()
        conn.execute(text("UPDATE features SET enabled = false"))
        conn.execute(text("UPDATE tenant_features SET enabled = false"))
        # The switch must really be off, or the run proves nothing.
        assert features, "no feature is registered"
        assert not conn.scalar(text("SELECT count(*) FROM features WHERE enabled"))
        assert not conn.scalar(text("SELECT count(*) FROM tenant_features WHERE enabled"))
    try:
        yield
    finally:
        _restore(engine, features, tenant_features)
        engine.dispose()


def _restore(engine: Engine, features: list[Any], tenant_features: list[Any]) -> None:
    with engine.begin() as conn:
        if not conn.scalar(text("SELECT to_regclass('public.features')")):
            # A later module emptied the schema, as a full run does: there is nothing to restore.
            return
        for key, enabled in features:
            conn.execute(
                text("UPDATE features SET enabled = :e WHERE key = :k"), {"e": enabled, "k": key}
            )
        for tenant_id, feature_key, enabled in tenant_features:
            conn.execute(
                text(
                    "UPDATE tenant_features SET enabled = :e"
                    " WHERE tenant_id = :t AND feature_key = :k"
                ),
                {"e": enabled, "t": tenant_id, "k": feature_key},
            )
