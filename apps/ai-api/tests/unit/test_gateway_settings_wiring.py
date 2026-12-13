"""The three `GATEWAY_*` settings reach every gateway and profile registry `app/` builds (PF-M1a,
FR-621, D-PF-15, ISS-11).

An AST scan of `app/`, so a new construction site that forgets the setting fails here by name:

- every `ProfileRegistry(...)` passes `ttl_s=<settings>.gateway_profile_cache_ttl_s`;
- every `Gateway(...)` passes `max_retries=`. Outside the three deliberate overrides it is
  `<settings>.gateway_max_retries`, with `retry_base_s=<settings>.gateway_retry_base_s` beside it;
- the classifier, the attention judge and the catch-up classifier keep the literal `0`
  (TG-M5 Finding 6, J2): a cut-off answer retried on a deterministic model comes back cut off,
  and each retry would hold the machine-wide `llm` lane.

One behavioural case proves the registry honours the TTL it is given.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import yaml
from app.application.gateway.registry import ProfileRegistry
from app.infrastructure.config import Settings

_APP = Path(__file__).resolve().parents[2] / "app"

# The components that deliberately never retry (FR-621): their `max_retries` stays the literal 0.
_DELIBERATE_ZERO_RETRIES = frozenset(
    {
        "workers/tasks/moderation/classify_message.py",
        "workers/tasks/moderation/judge_attention.py",
        "scripts/classify_chat.py",
    }
)

# The sites counted on 2026-12-12 (research F9, D-PF-15). A floor, not an exact count: a new site
# is welcome, as long as it is wired. The floor stops the scan from passing by finding nothing.
_MIN_REGISTRY_SITES = 9
_MIN_GATEWAY_SITES = 8


def _callee(func: ast.expr) -> str | None:
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


def _calls(name: str) -> Iterator[tuple[str, ast.Call]]:
    for path in sorted(_APP.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        relative = path.relative_to(_APP).as_posix()
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and _callee(node.func) == name:
                yield relative, node


def _keyword(call: ast.Call, name: str) -> ast.expr | None:
    for keyword in call.keywords:
        if keyword.arg == name:
            return keyword.value
    return None


def _is_setting(value: ast.expr | None, field: str) -> bool:
    return isinstance(value, ast.Attribute) and value.attr == field


def _is_literal_zero(value: ast.expr | None) -> bool:
    return isinstance(value, ast.Constant) and type(value.value) is int and value.value == 0


def test_every_profile_registry_passes_the_cache_ttl_setting() -> None:
    sites = list(_calls("ProfileRegistry"))
    assert len(sites) >= _MIN_REGISTRY_SITES, f"found only {len(sites)} ProfileRegistry sites"

    unwired = [
        f"{path}:{call.lineno}"
        for path, call in sites
        if not _is_setting(_keyword(call, "ttl_s"), "gateway_profile_cache_ttl_s")
    ]
    assert unwired == [], (
        "ProfileRegistry(...) must pass ttl_s=settings.gateway_profile_cache_ttl_s "
        f"(GATEWAY_PROFILE_CACHE_TTL_S): {unwired}"
    )


def test_every_gateway_passes_max_retries() -> None:
    sites = list(_calls("Gateway"))
    assert len(sites) >= _MIN_GATEWAY_SITES, f"found only {len(sites)} Gateway sites"

    missing = [
        f"{path}:{call.lineno}" for path, call in sites if _keyword(call, "max_retries") is None
    ]
    assert missing == [], f"Gateway(...) must pass max_retries= explicitly: {missing}"


def test_gateways_outside_the_deliberate_overrides_read_the_retry_settings() -> None:
    unwired = [
        f"{path}:{call.lineno}"
        for path, call in _calls("Gateway")
        if path not in _DELIBERATE_ZERO_RETRIES
        and not (
            _is_setting(_keyword(call, "max_retries"), "gateway_max_retries")
            and _is_setting(_keyword(call, "retry_base_s"), "gateway_retry_base_s")
        )
    ]
    assert unwired == [], (
        "Gateway(...) must pass max_retries=settings.gateway_max_retries and "
        "retry_base_s=settings.gateway_retry_base_s (GATEWAY_MAX_RETRIES, GATEWAY_RETRY_BASE_S): "
        f"{unwired}"
    )


@pytest.mark.parametrize("path", sorted(_DELIBERATE_ZERO_RETRIES))
def test_the_deliberate_overrides_keep_the_literal_zero(path: str) -> None:
    sites = [call for site, call in _calls("Gateway") if site == path]
    assert sites, f"{path} no longer builds a Gateway: update _DELIBERATE_ZERO_RETRIES"
    for call in sites:
        assert _is_literal_zero(_keyword(call, "max_retries")), (
            f"{path}:{call.lineno} must keep max_retries=0 (TG-M5 Finding 6)"
        )


# --- Behaviour: the registry honours the TTL it is given ---


class _CountingSessionFactory:
    """Stands in for `async_sessionmaker`: every session's query returns one active profile row,
    and `opened` counts the database reads."""

    def __init__(self) -> None:
        self.opened = 0

    def __call__(self) -> _CountingSessionFactory:
        self.opened += 1
        return self

    async def __aenter__(self) -> _CountingSessionFactory:
        return self

    async def __aexit__(self, *_exc: object) -> None:
        return None

    async def execute(self, _statement: object) -> Any:
        row = SimpleNamespace(
            id=1,
            name="local-llm",
            provider="ollama",
            model="m",
            role="llm",
            params={},
            is_active=True,
            base_url=None,
            dim=None,
            api_key_env=None,
        )
        return SimpleNamespace(first=lambda: row)


@pytest.mark.asyncio
async def test_a_registry_built_with_ttl_5_re_resolves_after_5_seconds() -> None:
    now = [0.0]
    sessions = _CountingSessionFactory()
    registry = ProfileRegistry(sessions, ttl_s=5, clock=lambda: now[0])  # type: ignore[arg-type]

    await registry.resolve("llm")
    assert sessions.opened == 1

    now[0] = 4.9
    await registry.resolve("llm")
    assert sessions.opened == 1, "a resolve inside the TTL must come from the cache"

    now[0] = 5.0
    await registry.resolve("llm")
    assert sessions.opened == 2, "a resolve at the TTL must read the profile again"


# --- The compose services that build gateways receive the three settings ----------------------

_COMPOSE = _APP.parents[2] / "infra" / "docker-compose.yml"
_WIRED_FIELDS = ("gateway_max_retries", "gateway_retry_base_s", "gateway_profile_cache_ttl_s")


@pytest.mark.parametrize(
    "service",
    [
        # The classifier worker: classify_message and judge_attention.
        "ai-classifier",
        # The operator's scripts (`make smoke-*`, `make qualify`, classify_chat) run here. D-PF-15:
        # they are the only place the retry pair takes effect (review fix, 2026-12-13).
        "migrate",
    ],
)
@pytest.mark.parametrize("field", _WIRED_FIELDS)
def test_each_gateway_building_service_passes_the_setting_through(service: str, field: str) -> None:
    """The image excludes `.env`, so a setting reaches a container only through its compose
    `environment`. Without it the code reads the setting and always gets the default."""
    alias = Settings.model_fields[field].alias
    default = Settings.model_fields[field].default
    environment = yaml.safe_load(_COMPOSE.read_text(encoding="utf-8"))["services"][service].get(
        "environment"
    ) or {}
    assert environment.get(alias) == f"${{{alias}:-{default}}}", (
        f"{service} must pass {alias} through from .env with its default {default}"
    )
