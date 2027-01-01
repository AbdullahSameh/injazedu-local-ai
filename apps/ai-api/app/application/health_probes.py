"""The one list of probes behind `/health` and the health recorder (PF-M3.2 D-PF-84), so a later
probe reaches both. Each probe is called through its module, so a test can stand one in.

Imports nothing from moderation: the Telegram probe is an opaque callable read off `app.state`
(D-TG-31).
"""

from __future__ import annotations

from collections.abc import Awaitable
from typing import Any

from app.application.health_service import ComponentReport, ProbeSpec
from app.application.probes import broker as broker_probe
from app.application.probes import database as database_probe
from app.application.probes import gateway_state as gateway_state_probe
from app.application.probes import ingress as ingress_probe
from app.application.probes import model_runtime as model_runtime_probe
from app.application.probes import queues as queues_probe
from app.application.probes import scheduler as scheduler_probe
from app.application.probes import worker as worker_probe


def optional_probes(state: Any) -> list[ProbeSpec]:
    """Adds a `ProbeSpec` for each composition-root-wired optional component — Telegram ingestion,
    CM-M1's messaging and CM-M2's files — only when its state attribute is present (D-TG-31)."""
    probes: list[ProbeSpec] = []
    ingestion_probe = getattr(state, "ingestion_probe", None)
    if ingestion_probe is not None:
        probes.append(ProbeSpec("telegram_ingestion", False, ingestion_probe))
    messaging_probe = getattr(state, "messaging_probe", None)
    if messaging_probe is not None:
        probes.append(ProbeSpec("messaging", False, messaging_probe))
    files_probe = getattr(state, "files_probe", None)
    if files_probe is not None:
        probes.append(ProbeSpec("files", False, files_probe))
    return probes


def build_probes(state: Any, *, http_timeout_s: float | None = None) -> list[ProbeSpec]:
    """Every probe, in `/health`'s order. `http_timeout_s` raises the HTTP limits of the model's and
    the webhook service's probes for the recorder; `/health` leaves them at their defaults."""
    settings = state.settings
    engine = state.engine
    redis_client = state.redis

    def model_runtime() -> Awaitable[ComponentReport]:
        arguments = (settings.ollama_base_url, engine, settings.gateway_capture_payloads)
        if http_timeout_s is None:
            return model_runtime_probe.check(*arguments)
        return model_runtime_probe.check(*arguments, timeout_s=http_timeout_s)

    def ingress() -> Awaitable[ComponentReport]:
        if http_timeout_s is None:
            return ingress_probe.check(engine)
        return ingress_probe.check(engine, timeout_s=http_timeout_s)

    return [
        ProbeSpec("database", database_probe.REQUIRED, lambda: database_probe.check(engine)),
        ProbeSpec("broker", broker_probe.REQUIRED, lambda: broker_probe.check(redis_client)),
        ProbeSpec(
            "worker",
            worker_probe.REQUIRED,
            lambda: worker_probe.check(redis_client, settings.worker_heartbeat_ttl_s),
        ),
        # PF-M1a (specs/014 contracts/health.md §1). Required: a dead scheduler or a late job
        # answers 503. Its thresholds travel in the scheduler's heartbeat, so no setting is read.
        ProbeSpec(
            "scheduler", scheduler_probe.REQUIRED, lambda: scheduler_probe.check(redis_client)
        ),
        ProbeSpec("model_runtime", model_runtime_probe.REQUIRED, model_runtime),
        # PF-M1a, optional: they report, and never change the overall verdict.
        ProbeSpec(
            "queues",
            queues_probe.REQUIRED,
            lambda: queues_probe.check(
                redis_client, oldest_degraded_s=settings.health_queue_oldest_degraded_s
            ),
        ),
        ProbeSpec(
            "gateway_state",
            gateway_state_probe.REQUIRED,
            lambda: gateway_state_probe.check(
                redis_client, engine, call_timeout_s=settings.gateway_call_timeout_s
            ),
        ),
        # PF-M4a, optional: the public webhook service (specs/021 contracts/ingress.md H1, H2).
        ProbeSpec("ingress", ingress_probe.REQUIRED, ingress),
        *optional_probes(state),
    ]
