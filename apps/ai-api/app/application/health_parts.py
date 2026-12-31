"""What System health says about each part, and when it changes its mind (PF-M3.2; specs/018
contracts/system-health.md H and R3; research D-PF-85, D-PF-86, D-PF-88).

Two pure functions: no clock, no database, no Redis. `judge()` turns one round of the `/health`
probes into a word and notes per part, and `settle()` decides which word is shown. The panel
receives the word and never the inputs.

A note is a code with whole numbers, so no title, address or error text can reach the table. The
panel holds one sentence per code. Its `HealthSentenceTest` reads the constants below from this
file, so a new part, code, queue or job without a sentence fails the build.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from app.application.health_service import ComponentReport, ComponentState, HealthReport

# H1, in the order of the screen.
PARTS: tuple[str, ...] = (
    "database",
    "redis",
    "worker",
    "classifier",
    "scheduler",
    "queues",
    "model",
    "telegram",
    "ingress",
    "messaging",
    "files",
)

WORKING = "working"
UNKNOWN = "unknown"
ATTENTION = "attention"
STOPPED = "stopped"

# H2, from best to worst.
STATES: tuple[str, ...] = (WORKING, UNKNOWN, ATTENTION, STOPPED)

# H4: the only names a note may hold. `test_health_parts.py` compares them with `DECLARED_QUEUES`
# and with the scheduler's registry.
QUEUES: tuple[str, ...] = (
    "default",
    "channel_inbound",
    "channel_outbound",
    "channel_media",
    "moderation_attention",
    "moderation_classify",
)
JOBS: tuple[str, ...] = (
    "retention_daily",
    "label_rounds",
    "channel_dispatch",
    "vault_upkeep",
    "channel_upkeep",
    "channel_tidy",
)

# H3, H4: every note code, with exactly the fields it carries.
NOTE_FIELDS: dict[str, tuple[str, ...]] = {
    "check_failed": (),
    "not_ready": (),
    "no_answer": (),
    "redis_unreachable": (),
    "processes": ("count",),
    "worker_gone": (),
    "classifier_gone": (),
    "scheduler_gone": (),
    "job_late": (),
    "job_started": ("job", "age_s"),
    "job_waiting": ("job",),
    "tasks_failed": ("queue", "count"),
    "tasks_waiting": ("queue", "count", "oldest_s"),
    "model_silent": (),
    "calls_paused": ("count",),
    "call_stuck": ("age_s",),
    "no_token": (),
    "token_refused": (),
    "telegram_silent": (),
    "stood_down": (),
    "never_polled": (),
    "last_poll": ("age_s",),
    "not_admin": ("count",),
    "updates_waiting": ("count", "oldest_s"),
    # PF-M4a (specs/021 contracts/ingress.md H1).
    "ingress_gone": (),
    "ingress_cannot_store": (),
    "channels_open": ("count",),
    "no_channel_open": (),
    "signatures_refused": ("count",),
    "unreadable_refused": ("count",),
    "last_delivery": ("age_s",),
    # CM-M1 (specs/020 contracts/messaging-core.md H2).
    "events_waiting": ("count", "oldest_s"),
    "events_failed": ("count",),
    "events_unroutable": ("count",),
    "sends_waiting": ("count", "oldest_s"),
    "sends_unconfirmed": ("count",),
    # PF-M4b (specs/022 contracts/webhook-addresses.md H3).
    "secrets_unreadable": ("count",),
    "tokens_ending": ("count",),
    # CM-M2 (specs/023 contracts/channels-panel.md S3).
    "accounts_blocked": ("count",),
    "app_secrets_wrong": ("count",),
    "apps_over_limit": ("count",),
    "replies_deferred": ("count",),
    "messages_unreadable": ("count",),
    "files_gone": (),
    "files_waiting": ("count", "oldest_s"),
    "files_lost": ("count",),
    "disk_low": (),
    "unknown_server": ("count",),
}

# The queues each worker part answers for (`--queues` in infra/docker-compose.yml).
_WORKER_QUEUES = ("default", "channel_inbound", "channel_outbound")
_CLASSIFIER_QUEUES = ("moderation_attention", "moderation_classify")
_FILE_QUEUES = ("channel_media",)

# EC-8: the bot is stopped once it has not asked Telegram for this long. It is the limit 014
# contracts/health.md §4 gives the outside monitor.
TELEGRAM_POLL_STOPPED_S = 120

Note = dict[str, Any]


@dataclass(frozen=True)
class Verdict:
    state: str
    notes: tuple[Note, ...] = ()


def note(code: str, **fields: str | int) -> Note:
    return {"code": code, **fields}


def checked_notes(notes: Sequence[Mapping[str, Any]]) -> list[Note]:
    """H4: the notes as they may be stored, or `ValueError`. The message names no value."""
    checked: list[Note] = []
    for item in notes:
        code = item.get("code")
        if not isinstance(code, str) or code not in NOTE_FIELDS:
            raise ValueError("a health note has an unknown code")
        if set(item) != {"code", *NOTE_FIELDS[code]}:
            raise ValueError(f"the health note {code} does not carry exactly its fields")
        for field in NOTE_FIELDS[code]:
            value = item[field]
            if field == "queue":
                valid = value in QUEUES
            elif field == "job":
                valid = value in JOBS
            else:
                valid = type(value) is int and value >= 0
            if not valid:
                raise ValueError(f"the health note {code} has a bad {field}")
        checked.append(dict(item))
    return checked


def judge(
    report: HealthReport,
    processes_by_queue: Mapping[str, frozenset[str]] | None,
    *,
    updates_oldest_limit_s: int,
) -> dict[str, Verdict]:
    """H3: one word and its notes per part. `processes_by_queue` holds the live worker processes
    that serve each queue, or None when the heartbeats could not be read."""
    components = report.components
    redis = _redis(components["broker"])
    through_redis = {
        "worker": _served(processes_by_queue, _WORKER_QUEUES, "worker_gone"),
        "classifier": _served(processes_by_queue, _CLASSIFIER_QUEUES, "classifier_gone"),
        "scheduler": _scheduler(components["scheduler"]),
        "queues": _queues(components["queues"]),
        "files": _files(processes_by_queue, components.get("files")),
    }
    if redis.state == STOPPED:
        # EC-2: these are read through Redis, so nobody can tell whether they run.
        unreachable = Verdict(UNKNOWN, (note("redis_unreachable"),))
        through_redis = dict.fromkeys(through_redis, unreachable)

    found = {
        "database": _database(components["database"]),
        "redis": redis,
        **through_redis,
        "model": _model(components["model_runtime"], components["gateway_state"]),
        "telegram": _telegram(components.get("telegram_ingestion"), updates_oldest_limit_s),
        "ingress": _ingress(components.get("ingress")),
        "messaging": _messaging(components.get("messaging")),
    }
    return {part: found[part] for part in PARTS}


_CHECK_FAILED = Verdict(UNKNOWN, (note("check_failed"),))


def _database(report: ComponentReport) -> Verdict:
    if report.status == ComponentState.OK:
        return Verdict(WORKING)
    return Verdict(STOPPED, (note("not_ready"),))


def _redis(report: ComponentReport) -> Verdict:
    if report.status == ComponentState.OK:
        return Verdict(WORKING)
    return Verdict(STOPPED, (note("no_answer"),))


def _served(
    processes_by_queue: Mapping[str, frozenset[str]] | None, queues: tuple[str, ...], gone: str
) -> Verdict:
    """FR-1020: working only when a live process serves every queue of the part."""
    if processes_by_queue is None:
        return _CHECK_FAILED
    serving = [processes_by_queue.get(queue, frozenset()) for queue in queues]
    if not all(serving):
        return Verdict(STOPPED, (note(gone),))
    return Verdict(WORKING, (note("processes", count=len(frozenset().union(*serving))),))


def _scheduler(report: ComponentReport) -> Verdict:
    if report.scheduler is None:
        return _CHECK_FAILED
    if report.status == ComponentState.DOWN:
        return Verdict(STOPPED, (note("scheduler_gone"),))
    jobs = report.scheduler["jobs"]
    # The names come from the scheduler's heartbeat, so only those known here become a note.
    notes = tuple(
        note("job_waiting", job=name)
        if jobs[name]["last_dispatch_age_s"] is None
        else note("job_started", job=name, age_s=jobs[name]["last_dispatch_age_s"])
        for name in JOBS
        if name in jobs
    )
    if report.status == ComponentState.DEGRADED:
        return Verdict(ATTENTION, (note("job_late"), *notes))
    return Verdict(WORKING, notes)


def _queues(report: ComponentReport) -> Verdict:
    if report.queues is None:
        return _CHECK_FAILED
    notes: list[Note] = []
    for name in QUEUES:
        queue = report.queues.get(name)
        if queue is None:
            continue
        if queue["dead_letters"]:
            notes.append(note("tasks_failed", queue=name, count=queue["dead_letters"]))
        if queue["waiting"]:
            # The age is missing only when the oldest task was taken between two reads.
            oldest_s = queue["oldest_waiting_age_s"] or 0
            notes.append(
                note("tasks_waiting", queue=name, count=queue["waiting"], oldest_s=oldest_s)
            )
    state = WORKING if report.status == ComponentState.OK else ATTENTION
    return Verdict(state, tuple(notes))


def _model(runtime: ComponentReport, gateway: ComponentReport) -> Verdict:
    if runtime.status != ComponentState.OK:
        return Verdict(STOPPED, (note("model_silent"),))
    # Without a gateway report (Redis is down) the runtime's own answer decides.
    if gateway.gateway_state is not None:
        open_breakers = len(gateway.gateway_state["open_breakers"])
        if open_breakers:
            return Verdict(ATTENTION, (note("calls_paused", count=open_breakers),))
        if gateway.status == ComponentState.DEGRADED:
            ages = [lane["age_s"] or 0 for lane in gateway.gateway_state["lanes"].values()]
            return Verdict(ATTENTION, (note("call_stuck", age_s=max(ages, default=0)),))
    return Verdict(WORKING)


def _telegram(report: ComponentReport | None, updates_oldest_limit_s: int) -> Verdict:
    if report is None or report.ingestion is None:
        return _CHECK_FAILED
    bot = report.ingestion
    if bot["credential"] == "absent":
        return Verdict(STOPPED, (note("no_token"),))
    if bot["bot_identity"] == "rejected":
        return Verdict(STOPPED, (note("token_refused"),))
    if bot["bot_identity"] != "resolved":
        return Verdict(ATTENTION, (note("telegram_silent"),))
    if bot["stood_down"]:
        return Verdict(STOPPED, (note("stood_down"),))
    poll_age_s = bot["seconds_since_last_poll"]
    if poll_age_s is None:
        return Verdict(STOPPED, (note("never_polled"),))
    # A poll stamped a moment ahead of this clock is a poll just now.
    last_poll = note("last_poll", age_s=max(poll_age_s, 0))
    if poll_age_s > TELEGRAM_POLL_STOPPED_S:
        return Verdict(STOPPED, (last_poll,))

    not_admin = len(bot["bot_not_admin_in"])
    waiting = bot["pending_updates"]
    oldest_s = bot["oldest_pending_update_age_s"] or 0
    notes: list[Note] = []
    if not_admin:
        notes.append(note("not_admin", count=not_admin))
    if waiting:
        notes.append(note("updates_waiting", count=waiting, oldest_s=oldest_s))
    notes.append(last_poll)
    if not_admin or oldest_s > updates_oldest_limit_s:
        return Verdict(ATTENTION, tuple(notes))
    return Verdict(WORKING, tuple(notes))


def _ingress(report: ComponentReport | None) -> Verdict:
    """PF-M4a (specs/021 contracts/ingress.md H1). The two counters are told and never judged: a
    stranger can send wrong signatures, so their number says nothing about the service."""
    if report is None or report.ingress is None:
        return _CHECK_FAILED
    found = report.ingress
    if not found["answers"]:
        return Verdict(STOPPED, (note("ingress_gone"),))
    if not found["can_store"]:
        return Verdict(STOPPED, (note("ingress_cannot_store"),))
    channels = found["channels_open"]
    notes = [note("channels_open", count=channels) if channels else note("no_channel_open")]
    if found["signatures_refused_1h"]:
        notes.append(note("signatures_refused", count=found["signatures_refused_1h"]))
    if found["unreadable_1h"]:
        notes.append(note("unreadable_refused", count=found["unreadable_1h"]))
    if found["last_delivery_age_s"] is not None:
        notes.append(note("last_delivery", age_s=found["last_delivery_age_s"]))
    return Verdict(WORKING, tuple(notes))


def _messaging(report: ComponentReport | None) -> Verdict:
    """CM-M1 (specs/020 contracts/messaging-core.md H2)."""
    if report is None or report.messaging is None:
        return _CHECK_FAILED
    found = report.messaging
    notes = [
        note(code, count=found[code], oldest_s=found[oldest])
        if oldest
        else note(code, count=found[code])
        for code, oldest in (
            ("events_waiting", "events_oldest_s"),
            ("events_failed", None),
            ("events_unroutable", None),
            ("sends_waiting", "sends_oldest_s"),
            ("sends_unconfirmed", None),
            ("secrets_unreadable", None),
            ("tokens_ending", None),
            ("accounts_blocked", None),
            ("app_secrets_wrong", None),
            ("apps_over_limit", None),
            ("replies_deferred", None),
            ("messages_unreadable", None),
        )
        if found[code]
    ]
    return Verdict(WORKING if report.status == ComponentState.OK else ATTENTION, tuple(notes))


def _files(
    processes_by_queue: Mapping[str, frozenset[str]] | None, report: ComponentReport | None
) -> Verdict:
    """CM-M2 (specs/023 contracts/channels-panel.md S1)."""
    served = _served(processes_by_queue, _FILE_QUEUES, "files_gone")
    if served.state != WORKING:
        return served
    if report is None or report.files is None:
        return _CHECK_FAILED
    found = report.files
    notes = list(served.notes)
    if found["without_room"]:
        notes.append(note("disk_low"))
    if found["unknown_server"]:
        notes.append(note("unknown_server", count=found["unknown_server"]))
    if found["files_waiting"]:
        notes.append(
            note("files_waiting", count=found["files_waiting"], oldest_s=found["files_oldest_s"])
        )
    if found["files_lost"]:
        notes.append(note("files_lost", count=found["files_lost"]))
    return Verdict(WORKING if report.status == ComponentState.OK else ATTENTION, tuple(notes))


def settle(shown: Verdict | None, previous: Verdict | None, now: Verdict) -> Verdict:
    """R3: what to show, from what is shown, what the round before found, and what this one found.

    Worse is shown only when the round before was worse too, and then as the milder of the two.
    Better is shown at once, except that a part turns `unknown` only after two rounds: a stopped
    part would otherwise look better only because it could no longer be checked.
    """
    if shown is None or previous is None or now.state == shown.state:
        return now
    if _rank(now) < _rank(shown) and now.state != UNKNOWN:
        return now
    if now.state == UNKNOWN and previous.state == UNKNOWN:
        return now
    if _rank(previous) > _rank(shown):
        return previous if _rank(previous) < _rank(now) else now
    return shown


def _rank(verdict: Verdict) -> int:
    return STATES.index(verdict.state)
