"""`ComponentReport` declares the three PF-M1a payload fields (contracts/health.md H3), CM-M1's
and PF-M4a's.

They must be declared: the frozen model silently drops an undeclared keyword (D-TG-32), which would
give a health payload with no scheduler, queue or gateway data in it, looking green throughout.
"""

from __future__ import annotations

import pytest
from app.application.health_service import ComponentReport, ComponentState, aggregate


@pytest.mark.parametrize("field", ["scheduler", "queues", "gateway_state", "messaging", "ingress"])
def test_field_is_declared_and_kept(field: str) -> None:
    payload = {"example": 1}
    report = ComponentReport(status=ComponentState.OK, required=False, **{field: payload})

    assert getattr(report, field) == payload
    assert report.model_dump()[field] == payload


@pytest.mark.parametrize("field", ["scheduler", "queues", "gateway_state", "messaging", "ingress"])
def test_field_defaults_to_none(field: str) -> None:
    report = ComponentReport(status=ComponentState.OK, required=True)

    assert getattr(report, field) is None


def test_aggregate_is_unchanged_by_the_new_fields() -> None:
    optional_degraded = ComponentReport(
        status=ComponentState.DEGRADED, required=False, queues={"default": {}}
    )
    required_ok = ComponentReport(status=ComponentState.OK, required=True)

    assert aggregate({"queues": optional_degraded, "database": required_ok}) == ComponentState.OK
