"""What a template needs, and whether it has it (CM-M2 T1545; FR-1536; specs/023
contracts/sending.md M4, M5). The panel's `TemplateValuesTest` reads the same cases."""

from __future__ import annotations

from typing import Any

import pytest
from app.domain.communication.templates import Needs, body_values, needs, template_fits

from tests.support.scripted_meta import examples

CASES: list[dict[str, Any]] = examples("template_values")  # type: ignore[assignment]


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
def test_what_a_template_needs(case: dict[str, Any]) -> None:
    wanted, found = case["needs"], needs(case["components"])
    if wanted is None:
        assert found is None
        return
    assert found == Needs(
        wanted["file"], tuple(wanted["header"]), tuple(wanted["body"]),
        tuple((place, name) for place, name in wanted["buttons"]),
    )  # fmt: skip


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
def test_nothing_missing_and_nothing_too_much(case: dict[str, Any]) -> None:
    for answer, tries in ((True, case["good"]), (False, case["bad"])):
        for each in tries:
            # PHP writes an empty object as a list.
            params = each["params"] or {}
            assert template_fits(case["components"], params, each["file"]) is answer, each


def test_the_values_in_the_templates_order() -> None:
    wanted = Needs(body=("1", "2"))
    in_order = [("1", "Sara"), ("2", "Arabic")]
    assert body_values(wanted, {"body": ["Sara", "Arabic"]}) == in_order
    assert body_values(wanted, {"body": {"2": "Arabic", "1": "Sara"}}) == in_order
    assert body_values(Needs(), {}) == []
