"""The rules of System health (PF-M3.2 FR-1011, FR-1012, FR-1015, SC-1009;
contracts/system-health.md H and R3). One case for each row of H3, each limit at its edge, and
each step of R3.

`judge()` and `settle()` are pure, so nothing here touches a database, Redis or a clock.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

import pytest
from app.application.health_parts import (
    ATTENTION,
    JOBS,
    NOTE_FIELDS,
    PARTS,
    QUEUES,
    STATES,
    STOPPED,
    UNKNOWN,
    WORKING,
    Verdict,
    checked_notes,
    judge,
    note,
    settle,
)
from app.application.health_service import ComponentReport, ComponentState, HealthReport
from app.infrastructure.queue import DECLARED_QUEUES

LIMIT_S = 900
OK, DEGRADED, DOWN = ComponentState.OK, ComponentState.DEGRADED, ComponentState.DOWN
# Amended by CM-M2 (2026-12-30), 023 Panel S1: the files are a part of their own, with a queue.
THROUGH_REDIS = ("worker", "classifier", "scheduler", "queues", "files")

# Amended by CM-M1 (2026-12-26), 020 Core H1: the worker serves two more queues.
WORKER_QUEUES = ("default", "channel_inbound", "channel_outbound")
ALL_SERVED = {
    **{name: frozenset({"w1", "w2"}) for name in WORKER_QUEUES},
    "moderation_attention": frozenset({"c1"}),
    "moderation_classify": frozenset({"c1"}),
    "channel_media": frozenset({"f1"}),
}
IDLE = {"waiting": 0, "delayed": 0, "oldest_waiting_age_s": None, "dead_letters": 0}
BOT = {
    "credential": "configured",
    "bot_identity": "resolved",
    "seconds_since_last_poll": 13,
    "pending_updates": 0,
    "oldest_pending_update_age_s": None,
    "stood_down": False,
    "bot_not_admin_in": [],
}


# CM-M1: what `MessagingCounts` holds when nothing waits.
QUIET = {
    "events_waiting": 0,
    "events_oldest_s": 0,
    "events_failed": 0,
    "events_unroutable": 0,
    "sends_waiting": 0,
    "sends_oldest_s": 0,
    "sends_unconfirmed": 0,
    # Amended by PF-M4b (2026-12-28), FR-1436.
    "secrets_unreadable": 0,
    "tokens_ending": 0,
    # Amended by CM-M2 (2026-12-30), 023 Panel S3.
    "accounts_blocked": 0,
    "app_secrets_wrong": 0,
    "apps_over_limit": 0,
    "replies_deferred": 0,
    "messages_unreadable": 0,
}

# CM-M2: what `FileCounts` holds when nothing waits.
NO_FILES = {
    "files_waiting": 0, "files_oldest_s": 0, "files_lost": 0, "without_room": 0,
    "unknown_server": 0,
}  # fmt: skip


# PF-M4a: what the webhook service's probe holds while no channel is open.
INGRESS = {
    "answers": True,
    "can_store": True,
    "channels_open": 0,
    "signatures_refused_1h": 0,
    "unreadable_1h": 0,
    "last_delivery_age_s": None,
}


def _report(status: ComponentState = OK, **blocks: Any) -> ComponentReport:
    return ComponentReport(status=status, required=False, **blocks)


def _job(age: int | None) -> dict[str, Any]:
    return {"holder": "3f2a9c0d", "jobs": {"retention_daily": {"last_dispatch_age_s": age}}}


def _gateway(breakers: int = 0, **ages: int | None) -> dict[str, Any]:
    lanes = {"llm": None, "embed": None, **ages}
    return {
        "open_breakers": [f"profile-{i}" for i in range(breakers)],
        "lanes": {name: {"held": age is not None, "age_s": age} for name, age in lanes.items()},
    }


def _judge(
    processes: dict[str, frozenset[str]] | None = ALL_SERVED, **components: ComponentReport
) -> dict[str, Verdict]:
    healthy = {
        "database": _report(),
        "broker": _report(),
        "worker": _report(),
        "scheduler": _report(scheduler=_job(57_890)),
        "model_runtime": _report(),
        "queues": _report(queues={name: IDLE for name in QUEUES}),
        "gateway_state": _report(gateway_state=_gateway()),
        "telegram_ingestion": _report(ingestion=BOT),
        "ingress": _report(ingress=INGRESS),
        "messaging": _report(messaging=QUIET),
        "files": _report(files=NO_FILES),
    }
    report = HealthReport(
        status=OK,
        checked_at=datetime.now(UTC),
        duration_ms=1,
        components={**healthy, **components},
    )
    verdicts = judge(report, processes, updates_oldest_limit_s=LIMIT_S)
    # Whatever the case, every part has a word and every note may be stored (H1, H2, H4).
    assert tuple(verdicts) == PARTS
    for verdict in verdicts.values():
        assert verdict.state in STATES
        assert checked_notes(verdict.notes) == list(verdict.notes)
    return verdicts


def test_the_names_a_note_may_hold_are_the_systems_own() -> None:
    from app.scheduler_main import build_registry

    assert QUEUES == DECLARED_QUEUES
    assert JOBS == tuple(job.name for job in build_registry())
    for name in (*PARTS, *QUEUES, *JOBS, *NOTE_FIELDS):
        assert re.fullmatch(r"[a-z_]{1,40}", name), name


def test_everything_works() -> None:
    verdicts = _judge()

    assert {verdict.state for verdict in verdicts.values()} == {WORKING}
    assert verdicts["worker"].notes == (note("processes", count=2),)
    assert verdicts["classifier"].notes == (note("processes", count=1),)
    assert verdicts["scheduler"].notes == (note("job_started", job="retention_daily", age_s=57890),)
    assert verdicts["telegram"].notes == (note("last_poll", age_s=13),)
    assert verdicts["queues"].notes == verdicts["model"].notes == ()
    assert verdicts["messaging"] == Verdict(WORKING)
    assert verdicts["files"] == Verdict(WORKING, (note("processes", count=1),))


@pytest.mark.parametrize("status", [DEGRADED, DOWN])
def test_the_database_and_redis_are_stopped_unless_their_probe_is_ok(
    status: ComponentState,
) -> None:
    assert _judge(database=_report(status))["database"] == Verdict(STOPPED, (note("not_ready"),))
    assert _judge(broker=_report(status))["redis"] == Verdict(STOPPED, (note("no_answer"),))


def test_while_redis_is_down_its_parts_are_unknown_and_never_stopped() -> None:
    # What the probes really give then: no block of their own, and no heartbeat to read.
    verdicts = _judge(
        None,
        broker=_report(DOWN),
        worker=_report(DOWN),
        scheduler=_report(DOWN),
        queues=_report(DOWN),
        gateway_state=_report(DOWN),
    )

    assert verdicts["redis"].state == STOPPED
    for part in THROUGH_REDIS:
        assert verdicts[part] == Verdict(UNKNOWN, (note("redis_unreachable"),)), part
    # The other three do not go through Redis, so they are still judged.
    for part in ("database", "model", "telegram", "ingress", "messaging"):
        assert verdicts[part].state == WORKING, part


def test_a_redis_that_fails_between_two_probes_still_leaves_its_parts_unknown() -> None:
    # The heartbeats, the scheduler and the queues answered, and then Redis did not.
    verdicts = _judge({}, broker=_report(DOWN), scheduler=_report(DOWN, scheduler=_job(None)))

    assert {verdicts[part].state for part in THROUGH_REDIS} == {UNKNOWN}


def test_the_redis_down_verdict_keeps_the_other_parts_own_words() -> None:
    verdicts = _judge(
        None,
        broker=_report(DOWN),
        model_runtime=_report(DOWN),
        telegram_ingestion=_report(ingestion={**BOT, "stood_down": True}),
    )
    assert verdicts["model"].state == verdicts["telegram"].state == STOPPED


@pytest.mark.parametrize(
    ("part", "component"),
    [
        ("scheduler", "scheduler"),
        ("queues", "queues"),
        ("telegram", "telegram_ingestion"),
        ("ingress", "ingress"),
        ("messaging", "messaging"),
        ("files", "files"),
    ],
)
def test_a_check_that_gave_no_result_is_unknown(part: str, component: str) -> None:
    verdict = _judge(**{component: _report(DOWN)})[part]
    assert verdict == Verdict(UNKNOWN, (note("check_failed"),))


def test_heartbeats_that_could_not_be_read_leave_both_workers_unknown() -> None:
    verdicts = _judge(None)
    for part in ("worker", "classifier"):
        assert verdicts[part] == Verdict(UNKNOWN, (note("check_failed"),)), part


# --- The two workers (FR-1020) ---


def test_a_stopped_classifier_leaves_the_worker_working() -> None:
    verdicts = _judge({name: frozenset({"w1"}) for name in WORKER_QUEUES})

    assert verdicts["worker"] == Verdict(WORKING, (note("processes", count=1),))
    assert verdicts["classifier"] == Verdict(STOPPED, (note("classifier_gone"),))


@pytest.mark.parametrize("queue", ["moderation_attention", "moderation_classify"])
def test_a_classifier_with_one_queue_unserved_is_stopped(queue: str) -> None:
    served = {name: processes for name, processes in ALL_SERVED.items() if name != queue}
    assert _judge(served)["classifier"].state == STOPPED


def test_a_stopped_worker_leaves_the_classifier_working() -> None:
    # Amended by CM-M1 (2026-12-26): one of its three queues unserved is enough.
    for queue in WORKER_QUEUES:
        verdicts = _judge(
            {name: processes for name, processes in ALL_SERVED.items() if name != queue}
        )
        assert verdicts["worker"] == Verdict(STOPPED, (note("worker_gone"),))
        assert verdicts["classifier"].state == WORKING


# --- Messaging (CM-M1; specs/020 contracts/messaging-core.md H2) ---


def test_messaging_tells_what_waits_and_what_failed() -> None:
    waiting = {**QUIET, "events_waiting": 2, "events_oldest_s": 9}
    assert _judge(messaging=_report(messaging=waiting))["messaging"] == Verdict(
        WORKING, (note("events_waiting", count=2, oldest_s=9),)
    )
    everything = {name: number for number, name in enumerate(QUIET, 1)}
    assert _judge(messaging=_report(DEGRADED, messaging=everything))["messaging"] == Verdict(
        ATTENTION,
        (
            note("events_waiting", count=1, oldest_s=2),
            note("events_failed", count=3),
            note("events_unroutable", count=4),
            note("sends_waiting", count=5, oldest_s=6),
            note("sends_unconfirmed", count=7),
            note("secrets_unreadable", count=8),
            note("tokens_ending", count=9),
            note("accounts_blocked", count=10),
            note("app_secrets_wrong", count=11),
            note("apps_over_limit", count=12),
            note("replies_deferred", count=13),
            note("messages_unreadable", count=14),
        ),
    )


# --- The files (CM-M2; specs/023 contracts/channels-panel.md S1, S3) ---


def test_files_without_a_process_are_stopped_and_the_worker_is_not() -> None:
    served = {name: who for name, who in ALL_SERVED.items() if name != "channel_media"}
    waiting = _report(DEGRADED, files={**NO_FILES, "files_waiting": 3, "files_oldest_s": 700})
    verdicts = _judge(served, files=waiting)
    assert verdicts["files"] == Verdict(STOPPED, (note("files_gone"),))
    assert verdicts["worker"].state == WORKING


def test_files_tell_what_waits_and_why() -> None:
    process = note("processes", count=1)
    waiting = {**NO_FILES, "files_waiting": 2, "files_oldest_s": 40, "files_lost": 1}
    notes = (process, note("files_waiting", count=2, oldest_s=40), note("files_lost", count=1))
    assert _judge(files=_report(files=waiting))["files"] == Verdict(WORKING, notes)
    assert _judge(files=_report(DEGRADED, files={**NO_FILES, "without_room": 5}))[
        "files"
    ] == Verdict(ATTENTION, (process, note("disk_low")))
    assert _judge(files=_report(DEGRADED, files={**NO_FILES, "unknown_server": 2}))[
        "files"
    ] == Verdict(ATTENTION, (process, note("unknown_server", count=2)))


def test_a_heartbeat_that_names_no_queue_counts_for_no_part() -> None:
    # `/health` calls the worker ok, because one heartbeat is alive.
    verdicts = _judge({}, worker=_report(OK))
    assert verdicts["worker"].state == verdicts["classifier"].state == STOPPED


def test_processes_are_counted_once_even_when_the_queues_are_split() -> None:
    split = {
        **ALL_SERVED,
        "moderation_attention": frozenset({"c1", "c2"}),
        "moderation_classify": frozenset({"c2", "c3"}),
    }
    assert _judge(split)["classifier"].notes == (note("processes", count=3),)


# --- The scheduler and the queues ---


def test_the_scheduler() -> None:
    def scheduler(status: ComponentState, age: int | None) -> Verdict:
        return _judge(scheduler=_report(status, scheduler=_job(age)))["scheduler"]

    waiting = note("job_waiting", job="retention_daily")
    started = note("job_started", job="retention_daily", age_s=90_000)
    assert scheduler(DOWN, None) == Verdict(STOPPED, (note("scheduler_gone"),))
    assert scheduler(DEGRADED, None) == Verdict(ATTENTION, (note("job_late"), waiting))
    assert scheduler(DEGRADED, 90_000) == Verdict(ATTENTION, (note("job_late"), started))
    assert scheduler(OK, None) == Verdict(WORKING, (waiting,))


def test_each_job_has_its_own_note_in_the_order_of_the_registry() -> None:
    # Added by DE-M1a (2026-12-25, sampling J1): the scheduler has two jobs.
    block = {
        "jobs": {
            "label_rounds": {"last_dispatch_age_s": 12},
            "retention_daily": {"last_dispatch_age_s": None},
        }
    }
    assert _judge(scheduler=_report(OK, scheduler=block))["scheduler"] == Verdict(
        WORKING,
        (
            note("job_waiting", job="retention_daily"),
            note("job_started", job="label_rounds", age_s=12),
        ),
    )


def test_a_job_name_from_redis_that_the_code_does_not_know_is_not_noted() -> None:
    block = {"jobs": {"someone@example.test": {"last_dispatch_age_s": 5}}}
    assert _judge(scheduler=_report(OK, scheduler=block))["scheduler"] == Verdict(WORKING)


def test_the_queues() -> None:
    def queues(status: ComponentState, **changed: dict[str, Any]) -> Verdict:
        block = {name: {**IDLE, **changed.get(name, {})} for name in QUEUES}
        return _judge(queues=_report(status, queues=block))["queues"]

    busy = {"waiting": 3, "oldest_waiting_age_s": 12}
    waiting = note("tasks_waiting", queue="default", count=3, oldest_s=12)
    failed = note("tasks_failed", queue="moderation_classify", count=167)
    assert queues(OK, default=busy) == Verdict(WORKING, (waiting,))
    assert queues(DEGRADED, default=busy, moderation_classify={"dead_letters": 167}) == Verdict(
        ATTENTION, (waiting, failed)
    )
    # The oldest task was taken between the probe's two reads.
    assert queues(OK, default={"waiting": 1}).notes == (
        note("tasks_waiting", queue="default", count=1, oldest_s=0),
    )


# --- The model ---


def test_the_model() -> None:
    def model(gateway: ComponentReport, runtime: ComponentState = OK) -> Verdict:
        return _judge(model_runtime=_report(runtime), gateway_state=gateway)["model"]

    stuck = _report(DEGRADED, gateway_state=_gateway(llm=400, embed=2))
    paused = _report(DEGRADED, gateway_state=_gateway(2, llm=400))
    assert model(stuck, DOWN) == Verdict(STOPPED, (note("model_silent"),))
    assert model(paused) == Verdict(ATTENTION, (note("calls_paused", count=2),))
    assert model(stuck) == Verdict(ATTENTION, (note("call_stuck", age_s=400),))
    # A call that is running normally, and a gateway probe that could not be read.
    assert model(_report(OK, gateway_state=_gateway(llm=30))) == Verdict(WORKING)
    assert model(_report(DOWN)) == Verdict(WORKING)


# --- The Telegram bot (D3, EC-7, EC-8) ---


def _telegram(status: ComponentState = OK, **changed: Any) -> Verdict:
    report = _report(status, ingestion={**BOT, **changed})
    return _judge(telegram_ingestion=report)["telegram"]


@pytest.mark.parametrize(
    ("changed", "state", "code"),
    [
        ({"credential": "absent", "bot_identity": "not_attempted"}, STOPPED, "no_token"),
        ({"bot_identity": "rejected"}, STOPPED, "token_refused"),
        ({"bot_identity": "unreachable"}, ATTENTION, "telegram_silent"),
        ({"stood_down": True}, STOPPED, "stood_down"),
        ({"seconds_since_last_poll": None}, STOPPED, "never_polled"),
        # First match wins: it is not an administrator either, and it stopped.
        ({"stood_down": True, "bot_not_admin_in": ["A group"]}, STOPPED, "stood_down"),
    ],
)
def test_a_bot_that_does_not_work_says_why(changed: dict[str, Any], state: str, code: str) -> None:
    assert _telegram(**changed) == Verdict(state, (note(code),))


def test_the_bot_is_stopped_after_120_seconds_without_asking_telegram() -> None:
    for age, state in ((120, WORKING), (121, STOPPED)):
        verdict = _telegram(seconds_since_last_poll=age)
        assert verdict == Verdict(state, (note("last_poll", age_s=age),))


def test_updates_need_attention_only_past_the_limit() -> None:
    def waiting(age: int) -> Verdict:
        return _telegram(pending_updates=4, oldest_pending_update_age_s=age)

    last_poll = note("last_poll", age_s=13)
    for age, state in ((LIMIT_S, WORKING), (LIMIT_S + 1, ATTENTION)):
        notes = (note("updates_waiting", count=4, oldest_s=age), last_poll)
        assert waiting(age) == Verdict(state, notes)


def test_groups_without_admin_rights_are_a_number_and_never_a_title() -> None:
    verdict = _telegram(bot_not_admin_in=["Leak Group One", "Leak Group Two"])

    assert verdict == Verdict(ATTENTION, (note("not_admin", count=2), note("last_poll", age_s=13)))


# --- H4: the guard on what may be stored ---


@pytest.mark.parametrize(
    "bad",
    [
        {"code": "Leak Group One"},
        {"code": None},
        {"count": 1},
        {"code": "not_admin", "count": 1, "title": "Leak Group One"},
        {"code": "not_admin"},
        {"code": "not_admin", "count": "someone@example.test"},
        {"code": "not_admin", "count": 1.5},
        {"code": "not_admin", "count": True},
        {"code": "not_admin", "count": -1},
        {"code": "not_admin", "count": None},
        {"code": "tasks_failed", "queue": "/var/lib/secret", "count": 1},
        {"code": "job_waiting", "job": "someone_else"},
        {"code": "job_waiting", "job": ["retention_daily"]},
    ],
)
def test_a_note_with_anything_else_is_refused_and_the_refusal_names_no_value(
    bad: dict[str, Any],
) -> None:
    with pytest.raises(ValueError) as error:
        checked_notes([note("no_answer"), bad])
    for text in ("Leak", "example.test", "secret", "someone_else"):
        assert text not in str(error.value)


# --- R3: settle() ---


def _verdict(state: str, which: str = "now") -> Verdict:
    """The three rounds carry different notes, so a case also tells whose notes are shown."""
    return Verdict(state, (note("processes", count={"shown": 1, "previous": 2, "now": 3}[which]),))


@pytest.mark.parametrize(
    ("shown", "previous", "now", "expected"),
    [
        # The same word: the newest numbers.
        (WORKING, WORKING, WORKING, "now"),
        (STOPPED, STOPPED, STOPPED, "now"),
        # Better at once.
        (STOPPED, STOPPED, WORKING, "now"),
        (STOPPED, STOPPED, ATTENTION, "now"),
        (ATTENTION, ATTENTION, WORKING, "now"),
        (UNKNOWN, UNKNOWN, WORKING, "now"),
        # Worse once is held, with its earlier notes.
        (WORKING, WORKING, ATTENTION, "shown"),
        (WORKING, WORKING, STOPPED, "shown"),
        (ATTENTION, ATTENTION, STOPPED, "shown"),
        (UNKNOWN, UNKNOWN, STOPPED, "shown"),
        (UNKNOWN, UNKNOWN, ATTENTION, "shown"),
        # Worse twice, and then as the milder of the two.
        (WORKING, STOPPED, STOPPED, "now"),
        (WORKING, STOPPED, ATTENTION, "now"),
        (WORKING, ATTENTION, STOPPED, "previous"),
        (WORKING, UNKNOWN, STOPPED, "previous"),
        (UNKNOWN, STOPPED, STOPPED, "now"),
        # Unknown takes two rounds, whatever the part was before.
        (WORKING, WORKING, UNKNOWN, "shown"),
        (WORKING, UNKNOWN, UNKNOWN, "now"),
        (WORKING, STOPPED, UNKNOWN, "now"),
        (ATTENTION, ATTENTION, UNKNOWN, "shown"),
        (ATTENTION, UNKNOWN, UNKNOWN, "now"),
        (ATTENTION, STOPPED, UNKNOWN, "now"),
        (STOPPED, STOPPED, UNKNOWN, "shown"),
        (STOPPED, UNKNOWN, UNKNOWN, "now"),
    ],
)
def test_settle(shown: str, previous: str, now: str, expected: str) -> None:
    rounds = {
        "shown": _verdict(shown, "shown"),
        "previous": _verdict(previous, "previous"),
        "now": _verdict(now, "now"),
    }
    assert settle(rounds["shown"], rounds["previous"], rounds["now"]) == rounds[expected]


@pytest.mark.parametrize("state", STATES)
def test_the_first_round_after_a_start_is_shown_as_it_is(state: str) -> None:
    assert settle(None, None, _verdict(state)) == _verdict(state)


def test_redis_and_its_parts_change_in_the_same_round() -> None:
    """EC-2, end to end: no round shows a part as unknown because of Redis while Redis still says
    Working, and none shows one of the four as Stopped."""
    up = {**_judge()}
    down = _judge(None, broker=_report(DOWN), scheduler=_report(DOWN), queues=_report(DOWN))
    shown, previous = up, up
    seen = []
    for found in (down, down, down, up):
        shown = {part: settle(shown[part], previous[part], found[part]) for part in PARTS}
        previous = found
        seen.append((shown["redis"].state, {shown[part].state for part in THROUGH_REDIS}))

    assert seen == [
        (WORKING, {WORKING}),
        (STOPPED, {UNKNOWN}),
        (STOPPED, {UNKNOWN}),
        (WORKING, {WORKING}),
    ]
