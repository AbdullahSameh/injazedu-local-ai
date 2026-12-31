"""Drawing the requested round, through `ai_app`'s own login (DE-M1a FR-1103, FR-1104, FR-1111,
FR-1112, FR-1131, SC-1109, SC-1112; contracts/sampling.md J and N).

The draw owns its transactions, so these rows are committed and removed afterwards. No label is
ever written here: `0018` refuses its downgrade while one exists.
"""

from __future__ import annotations

import io
import json
import logging
import os
import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from typing import Any

import pytest
import sqlalchemy as sa
from app.application.labelling import rounds
from app.application.labelling.rounds import draw_requested_round
from app.application.moderation import label_frame
from app.domain.platform.tenancy import TenantId
from app.infrastructure.logging import JsonFormatter
from app.workers.tasks.labelling import TelegramBursts, draw_label_rounds
from sqlalchemy import Connection, Engine, create_engine, event, text
from sqlalchemy.pool import NullPool

from tests.labelling.conftest import Planted, riyadh, role_url
from tests.platform.conftest import add_user
from tests.platform.labelling_rows import ROUND, insert

ONE = TenantId(1)
SOURCE = TelegramBursts(90)
SECRET = "نص سري لا يخرج"
NAMES = ("Planted Title", "Planted Person", "planted_handle")
LABELLING = ("decision_labels", "label_samples", "label_strata", "label_rounds")
MODERATION = (
    "telegram_messages", "telegram_updates", "telegram_users", "telegram_chats", "moderators",
    "moderator_group_assignments", "attention_items", "moderation_incidents", "moderation_actions",
    "message_classifications", "message_classification_attempts", "message_attention_judgements",
    "message_attention_attempts", "alerts", "alert_rules", "model_runs", "audit_events",
)  # fmt: skip
NEVER_READ = (
    "attention_items", "moderation_incidents", "moderation_actions", "message_classifications",
    "message_attention_judgements", "alerts", "model_runs",
)  # fmt: skip


@pytest.fixture
def owner(at_head: None) -> Iterator[Engine]:
    engine = create_engine(os.environ["TEST_DATABASE_URL"], poolclass=NullPool)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def app_engine(at_head: None) -> Iterator[Engine]:
    engine = create_engine(role_url("ai_app"), poolclass=NullPool)
    try:
        yield engine
    finally:
        engine.dispose()


class World:
    """A committed group and its rounds."""

    def __init__(self, owner: Engine) -> None:
        self.owner = owner
        self.expected: dict[str, int] = {}
        with owner.begin() as conn:
            self.marks = {t: _last_id(conn, t) for t in (*MODERATION, "users")}
            self.user = add_user(conn, "round-owner")
            planted = Planted(conn)
            self.group_id = planted.group_id

    def plant(self, build: Callable[[Planted], Any]) -> Any:
        with self.owner.begin() as conn:
            planted = Planted.__new__(Planted)
            Planted.__init__(planted, conn)
            result = build(planted)
            self.group_id = planted.group_id
            return result

    def request(self, **changed: Any) -> int:
        with self.owner.begin() as conn:
            row = {
                **ROUND,
                "first_day": "'2026-12-01'",
                "last_day": "'2026-12-14'",
                "group_id": str(self.group_id),
                "requested_by_user_id": str(self.user),
            }
            return insert(conn, "label_rounds", row, **changed)

    def row(self, round_id: int) -> sa.Row[Any]:
        return self.all("SELECT * FROM label_rounds WHERE id = :id", id=round_id)[0]

    def all(self, sql: str, **values: Any) -> Sequence[sa.Row[Any]]:
        with self.owner.connect() as conn:
            return conn.execute(text(sql), values).all()

    def remove(self) -> None:
        with self.owner.begin() as conn:
            for table in LABELLING:
                conn.execute(text(f"DELETE FROM {table}"))
            for table in (
                "telegram_messages", "telegram_updates", "moderator_group_assignments",
                "moderators", "telegram_users", "telegram_chats", "users",
            ):  # fmt: skip
                conn.execute(text(f"DELETE FROM {table} WHERE id > :id"), {"id": self.marks[table]})


def _last_id(conn: Connection, table: str) -> int:
    return conn.scalar(text(f"SELECT coalesce(max(id), 0) FROM {table}"))


@pytest.fixture
def world(owner: Engine) -> Iterator[World]:
    planted = World(owner)
    try:
        yield planted
    finally:
        planted.remove()


def _busy(p: Planted) -> dict[str, int]:
    return p.busy_period(riyadh("2026-12-01 09:00"), weeks=2, a_day=3)


def _draw(engine: Engine, source: Any = SOURCE) -> str | None:
    with engine.connect() as conn:
        return draw_requested_round(conn, ONE, source)


def test_a_full_draw(world: World, app_engine: Engine) -> None:
    expected = world.plant(_busy)
    round_id = world.request(size_open=60, size_declined=70, twice_each=10)
    assert _draw(app_engine) == "ready"

    drawn = world.row(round_id)
    assert (drawn.status, drawn.failure) == ("ready", None)
    assert (drawn.rule_version, drawn.burst_gap_s) == (1, 90)
    assert (drawn.without_text, drawn.acknowledgements) == (0, 0)
    assert drawn.drawn_at is not None and drawn.closed_at is None

    strata = world.all("SELECT * FROM label_strata ORDER BY id")
    assert len(strata) == 7 * 2
    totals: dict[str, int] = {}
    for cell in strata:
        totals[cell.stratum] = totals.get(cell.stratum, 0) + cell.population
    assert totals == expected
    for half, size in (("open", 60), ("declined", 70)):
        assert sum(c.sampled for c in strata if c.stratum.startswith(half)) == size

    samples = world.all("""
        SELECT s.*, c.stratum FROM label_samples s
        JOIN label_strata c ON c.tenant_id = s.tenant_id AND c.id = s.stratum_id
    """)
    assert len(samples) == 130
    for half in ("open", "declined"):
        twice = [s for s in samples if s.stratum.startswith(half) and s.labels_needed == 2]
        assert len(twice) == 10
    for sample in samples:
        assert sample.subject_id == sample.message_ids[0]
        assert len(sample.earlier_ids) <= 5
        assert bool(sample.replied_to_ids) == (
            sample.stratum in ("open_exchange", "open_reply", "declined_ack")
        )
    # Nothing is left to do, and the round is not drawn a second time.
    assert _draw(app_engine) is None
    assert world.row(round_id) == drawn


def test_no_request_is_one_small_query(world: World, app_engine: Engine) -> None:
    statements = _statements(app_engine)
    assert _draw(app_engine) is None
    assert len([s for s in statements if "label_rounds" in s]) == 1
    assert len(statements) == 2  # the organisation's context, and the look


def test_nothing_to_label(world: World, app_engine: Engine) -> None:
    def build(p: Planted) -> None:
        p.message(p.member(), riyadh("2026-12-03 10:00"), None)
        p.message(p.member(), riyadh("2026-12-03 10:00"), "شكرا")
        p.message(p.member(), riyadh("2026-12-20 10:00"), "متى؟")

    world.plant(build)
    round_id = world.request()
    assert _draw(app_engine) == "failed"
    row = world.row(round_id)
    assert (row.status, row.failure, row.drawn_at) == ("failed", "nothing_to_label", None)
    assert (row.without_text, row.acknowledgements) == (1, 1)
    assert not world.all("SELECT id FROM label_strata")
    # A failed round is final, and leaves room for the next one.
    assert _draw(app_engine) is None
    world.request(number=2)


class _BreaksHalfway:
    def read_frame(self, conn: Connection, **asked: Any) -> label_frame.Frame:
        return SOURCE.read_frame(conn, **asked)

    def read_context(self, conn: Connection, bursts: Mapping[int, Sequence[int]]) -> Any:
        assert conn.scalar(text("SELECT count(*) FROM label_strata")) == 14
        conn.execute(text("SELECT CAST(:value AS integer)"), {"value": SECRET})


@pytest.fixture
def log_lines(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> Callable[[], list[dict[str, Any]]]:
    """Everything any logger writes, through the production formatter."""
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    for log in (logging.getLogger(), rounds.logger):
        # Alembic's fileConfig disables existing loggers and replaces the root handler.
        monkeypatch.setattr(log, "disabled", False)
        monkeypatch.setattr(log, "propagate", True)
    monkeypatch.setattr(logging.getLogger(), "handlers", [handler])
    caplog.set_level(logging.DEBUG)  # Not the attribute: loggers remember what they skipped.
    return lambda: [json.loads(line) for line in stream.getvalue().splitlines()]


def test_an_error_leaves_nothing_and_says_so(
    world: World, app_engine: Engine, log_lines: Callable[[], list[dict[str, Any]]]
) -> None:
    world.plant(_busy)
    round_id = world.request()
    assert _draw(app_engine, _BreaksHalfway()) == "failed"
    row = world.row(round_id)
    assert (row.status, row.failure, row.rule_version) == ("failed", "error", None)
    assert not world.all("SELECT id FROM label_strata")
    (line,) = [line for line in log_lines() if line["logger"] == rounds.logger.name]
    assert (line["level"], line["item_id"], line["tenant_id"]) == ("ERROR", round_id, 1)
    assert line["message"] == "label round draw failed (DataError)"
    assert "exc_info" not in line


def test_a_group_that_is_gone_is_an_error(world: World, app_engine: Engine) -> None:
    round_id = world.request(group_id=0)
    assert _draw(app_engine) == "failed"
    assert world.row(round_id).failure == "error"


def test_two_workers_at_once_draw_once(world: World, app_engine: Engine) -> None:
    world.plant(_busy)
    round_id = world.request()
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: _draw(app_engine), range(2)))
    assert sorted(results, key=str) == [None, "ready"]
    assert world.row(round_id).status == "ready"
    assert len(world.all("SELECT id FROM label_strata")) == 14


def test_a_closed_round_is_not_drawn(world: World, app_engine: Engine) -> None:
    world.plant(_busy)
    round_id = world.request(status="'closed'", closed_at="now()", closed_by_user_id=world.user)
    assert _draw(app_engine) is None
    assert world.row(round_id).status == "closed"


def test_another_organisations_round_is_not_drawn(world: World, app_engine: Engine) -> None:
    round_id = world.request()
    with app_engine.connect() as conn:
        assert draw_requested_round(conn, TenantId(2), SOURCE) is None
    assert world.row(round_id).status == "requested"


def _statements(engine: Engine) -> list[str]:
    seen: list[str] = []
    event.listen(engine, "before_cursor_execute", lambda _c, _cur, sql, *_rest: seen.append(sql))
    return seen


def test_it_only_reads_moderation_and_never_an_outcome(world: World, app_engine: Engine) -> None:
    """SC-1109, N1 and N2."""
    world.plant(_busy)
    world.request()

    def contents() -> dict[str, Any]:
        return {
            table: world.all(
                f"SELECT count(*), md5(string_agg(t::text, '' ORDER BY id)) FROM {table} t"
            )[0]
            for table in MODERATION
        }

    before = contents()
    statements = _statements(app_engine)
    assert _draw(app_engine) == "ready"
    assert contents() == before
    sent = "\n".join(statements).lower()
    for table in NEVER_READ:
        assert not re.search(rf"\b{table}\b", sent), table
    written = {m[1] for m in re.finditer(r"(?:insert into|update|delete from)\s+(\w+)", sent)}
    assert written <= {"label_rounds", "label_strata", "label_samples", "skip"}
    assert "for update" not in sent.replace("for update skip locked", "")


def test_no_text_title_or_name_leaves_the_messages(
    world: World, app_engine: Engine, log_lines: Callable[[], list[dict[str, Any]]]
) -> None:
    """SC-1112, N3."""

    def build(p: Planted) -> None:
        p.group_id = p.group(NAMES[0])
        amal = p.moderator(NAMES[2])
        said = p.message(amal, riyadh("2026-12-03 09:59"), SECRET, by_moderator=True)
        sender = p.member("asker_handle", display_name=NAMES[1])
        p.message(sender, riyadh("2026-12-03 10:00"), f"{SECRET}؟ @{NAMES[2]}", reply_to=said)

    world.plant(build)
    world.request()
    assert _draw(app_engine) == "ready"
    stored = "".join(
        str(tuple(row)) for table in LABELLING for row in world.all(f"SELECT * FROM {table}")
    )
    logged = json.dumps(log_lines(), ensure_ascii=False)
    for word in (SECRET, *NAMES, "asker_handle"):
        assert word not in stored
        assert word not in logged


def test_the_actor_draws_through_its_own_connection(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """J1 and J5: the whole path that the scheduler starts, on the worker's default queue."""
    world.plant(_busy)
    round_id = world.request()
    monkeypatch.setenv("DATABASE_URL", role_url("ai_app").render_as_string(hide_password=False))
    draw_label_rounds.fn(1)
    assert world.row(round_id).status == "ready"
    assert draw_label_rounds.queue_name == "default"
    assert draw_label_rounds.options["max_retries"] == 0


def test_the_period_is_the_rounds_own(world: World, app_engine: Engine) -> None:
    asked: dict[str, Any] = {}

    class Source:
        def read_frame(self, conn: Connection, **values: Any) -> label_frame.Frame:
            asked.update(values)
            return SOURCE.read_frame(conn, **values)

        read_context = SOURCE.read_context

    world.plant(_busy)
    world.request()
    assert _draw(app_engine, Source()) == "ready"
    assert asked == {
        "group_id": world.group_id,
        "first_day": date(2026, 12, 1),
        "last_day": date(2026, 12, 14),
    }


def test_another_organisations_actor_leaves_the_round_alone(
    world: World, app_engine: Engine
) -> None:
    """G3 of PF-M3: the actor's `tenant_id` decides whose round is drawn."""
    round_id = world.request()
    with app_engine.connect() as conn:
        assert draw_requested_round(conn, TenantId(999_999), SOURCE) is None
    assert world.row(round_id).status == "requested"
    with app_engine.connect() as conn:
        assert draw_requested_round(conn, ONE, SOURCE) is not None
    assert world.row(round_id).status != "requested"
