"""One question to Meta, from the row to its answer (CM-M2, FR-1501, FR-1502; specs/023
contracts/asking-meta.md Q, C4, R, T; D-CM-47).

The panel, a job or a piece of news adds the row; the dispatcher hands it out; the worker takes it,
asks without an open transaction, and stores the answer in one step. It asks once: whoever wants to
know again asks again.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Connection, text
from sqlalchemy.ext.asyncio import AsyncConnection

from app.application.communication.credentials import Held, NoCredential, held_by, pin_of
from app.application.communication.history import record
from app.application.communication.meta_state import (
    AskedAbout,
    store_answer,
    store_payment_needed,
    store_templates,
    store_try,
)
from app.application.communication.renewal import Renewing, begin, finish, users_of
from app.application.platform.tenancy import load_tenant_subject, tenant_transaction
from app.domain.communication.events import Follow
from app.domain.platform.tenancy import TenantId
from app.infrastructure.vault import KeyRing
from app.providers.channels.base import Secret
from app.providers.channels.whatsapp_cloud.account import (
    AccountAnswer,
    ask_about,
    register,
    subscribe,
)
from app.providers.channels.whatsapp_cloud.graph import Graph, Transport, new_transport
from app.providers.channels.whatsapp_cloud.renewal import Renewal, renew
from app.providers.channels.whatsapp_cloud.templates import TemplatesAnswer, read_templates

HAND_OUT_AGAIN_S = 60
# G7. Meta may be silent for ten seconds each time, and for templates for ninety. The worker has
# four threads for all organisations.
AT_ONCE = 2
# Q4. Whoever took it is gone, or nobody came.
TAKEN_FOR_S = 120
WAITS_FOR_S = 900
# Q5: news cause no flood of calls.
PAUSE_S = 60
# R3. Meta blocks a number for 72 hours after ten tries.
MOST_TRIES = 10
TRIES_COUNT_FOR_H = 72
TOO_MANY_TRIES = "133016"

# What the templates' question may find out by the way, and only the other one may say for sure.
_ABOUT_OUR_ACCESS = frozenset({"token_invalid", "no_access", "account_restricted"})

Answer = AccountAnswer | TemplatesAnswer | Renewal

_CLOSED = "sealed_pin = NULL, pin_key_id = NULL, answered_at = now()"
_OPEN_AGAIN = (
    "asked_at = now(), handed_out_at = NULL, taken_at = NULL, answered_at = NULL, code = NULL,"
    " details = '{}'"
)


@dataclass(frozen=True)
class Question:
    """One that was taken: nobody else asks it now."""

    id: int
    kind: str
    taken_at: datetime
    about: AskedAbout
    app_id: str
    held: Held
    number_id: int | None
    number: str | None
    pin: Secret | None
    renewing: Renewing | None


# --- Asked by the system ---


def ask(
    conn: Connection, tenant_id: TenantId, connection_id: int, kind: str, *, at_once: bool = False
) -> None:
    """A job uses its row again and again (D-CM-47). `at_once` leaves out the pause between two
    questions: it is for what a person has just done. If the question is being asked right now, the
    answer may be older than the reason to ask, so it is asked once more afterwards."""
    pause = "0" if at_once else str(PAUSE_S)
    conn.execute(
        text(f"""
        INSERT INTO meta_questions AS q (tenant_id, connection_id, kind) VALUES (:t, :c, :k)
        ON CONFLICT (tenant_id, connection_id, kind) WHERE asked_by_user_id IS NULL
        DO UPDATE SET
            asked_at = CASE WHEN q.answered_at IS NULL THEN q.asked_at ELSE now() END,
            not_before = CASE
                WHEN q.answered_at IS NOT NULL
                    THEN greatest(now(), q.answered_at + make_interval(secs => {pause}))
                WHEN q.taken_at IS NOT NULL
                    THEN greatest(now(), q.taken_at + make_interval(secs => {pause}),
                                  q.taken_at + interval '1 millisecond')
                ELSE CASE WHEN :once THEN least(q.not_before, now()) ELSE q.not_before END END,
            handed_out_at = CASE WHEN q.answered_at IS NULL THEN q.handed_out_at END,
            taken_at = CASE WHEN q.answered_at IS NULL THEN q.taken_at END,
            answered_at = NULL, code = NULL, details = '{{}}'
        """),
        {"t": tenant_id, "c": connection_id, "k": kind, "once": at_once},
    )


def follow_up(
    conn: Connection, tenant_id: TenantId, number_id: int, follow: Follow | None
) -> None:
    """sending.md E: what a refusal of Meta is a reason for. In the caller's step."""
    match follow:
        case "ask_connection":
            ask_about_number(conn, tenant_id, number_id)
        case "ask_templates":
            ask_about_number(conn, tenant_id, number_id, "templates")
        case "payment":
            store_payment_needed(conn, tenant_id, number_id)


def ask_about_number(
    conn: Connection, tenant_id: TenantId, number_id: int, kind: str = "connection"
) -> None:
    """Q5: Meta refused something for this number. In the caller's step."""
    connection_id = conn.scalar(
        text("""
        SELECT connection_id FROM channel_readiness
        WHERE tenant_id = :t AND channel_account_id = :n AND token_secret_id IS NOT NULL
        """),
        {"t": tenant_id, "n": number_id},
    )
    if connection_id is not None:
        ask(conn, tenant_id, connection_id, kind)


# --- The dispatcher's share ---


def close_abandoned(conn: Connection, tenant_id: TenantId) -> None:
    """Q4, for a suspended organisation too: no PIN stays behind. One that somebody wanted to ask
    again meanwhile is open again."""
    with tenant_transaction(conn, tenant_id):
        conn.execute(
            text(f"""
            UPDATE meta_questions SET {_CLOSED}, code = 'interrupted'
            WHERE tenant_id = :t AND answered_at IS NULL AND (
                taken_at < now() - make_interval(secs => :taken) AND not_before <= taken_at
                OR taken_at IS NULL
                   AND greatest(asked_at, not_before) < now() - make_interval(secs => :waits))
            """),
            {"t": tenant_id, "taken": TAKEN_FOR_S, "waits": WAITS_FOR_S},
        )
        conn.execute(
            text(f"""
            UPDATE meta_questions SET {_OPEN_AGAIN}
            WHERE tenant_id = :t AND answered_at IS NULL
              AND taken_at < now() - make_interval(secs => :taken)
            """),
            {"t": tenant_id, "taken": TAKEN_FOR_S},
        )


def due_questions(conn: Connection, tenant_id: TenantId) -> list[int]:
    """Q1, G7: at most two of an organisation at a time, a person's before a job's. One whose
    connection is being asked about waits for that to end. Handing one out twice does no harm: it is
    taken once."""
    with tenant_transaction(conn, tenant_id):
        # Two passes at once would each count without the other's.
        conn.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended('meta:questions:' || :t, 0))"),
            {"t": str(int(tenant_id))},
        )
        return sorted(
            conn.scalars(
                text("""
                WITH running AS (
                    SELECT connection_id FROM meta_questions
                    WHERE tenant_id = :t AND answered_at IS NULL
                      AND (taken_at > now() - make_interval(secs => :taken)
                           OR taken_at IS NULL
                              AND handed_out_at >= now() - make_interval(secs => :again))
                ), first AS (
                    SELECT DISTINCT ON (connection_id) id, asked_by_user_id IS NULL AS of_a_job
                    FROM meta_questions
                    WHERE tenant_id = :t AND answered_at IS NULL AND taken_at IS NULL
                      AND not_before <= now()
                      AND connection_id NOT IN (SELECT connection_id FROM running)
                      AND EXISTS (SELECT FROM tenants WHERE id = :t AND status = 'active')
                    ORDER BY connection_id, asked_by_user_id IS NULL, id
                ), due AS MATERIALIZED (
                    SELECT id FROM first ORDER BY of_a_job, id
                    LIMIT greatest(0, :most - (SELECT count(*) FROM running))
                )
                UPDATE meta_questions q SET handed_out_at = now() FROM due
                WHERE q.tenant_id = :t AND q.id = due.id AND q.answered_at IS NULL
                  AND q.taken_at IS NULL RETURNING q.id
                """),
                {"t": tenant_id, "taken": TAKEN_FOR_S, "again": HAND_OUT_AGAIN_S, "most": AT_ONCE},
            )
        )


# --- The worker's share ---


async def answer_question(
    conn: AsyncConnection,
    tenant_id: TenantId,
    question_id: int,
    keys: KeyRing,
    transport: Transport = new_transport,
) -> list[int]:
    """Returns the organisation's next questions, already handed out. After one that was not asked
    the next pass of the dispatcher does that."""
    question = await conn.run_sync(_take, tenant_id, question_id, keys)
    if question is None:
        return []
    answer = await _asked(question, transport)
    await conn.run_sync(_store, tenant_id, question, answer)
    return await conn.run_sync(due_questions, tenant_id)


async def _asked(question: Question, transport: Transport) -> Answer:
    credentials, waba_id = question.held.credentials, question.about.waba_id
    if question.renewing is not None:
        of = question.renewing
        return await renew(credentials, transport, question.app_id, of.accounts, of.ends)
    async with Graph(credentials, transport) as graph:
        if question.kind == "templates":
            return await read_templates(graph, waba_id)
        if question.kind == "subscribe":
            return AccountAnswer(await subscribe(graph, waba_id))
        if question.number is not None and question.pin is not None:
            return AccountAnswer(await register(graph, question.number, question.pin))
        return await ask_about(graph, credentials.token, question.app_id, waba_id)


def _take(
    conn: Connection, tenant_id: TenantId, question_id: int, keys: KeyRing
) -> Question | None:
    """Q2. Whatever happens after this step, the question was asked once, and its PIN is gone."""
    with tenant_transaction(conn, tenant_id):
        load_tenant_subject(conn, "meta_questions", tenant_id, question_id)
        ids = {"t": tenant_id, "q": question_id}
        row = conn.execute(
            text("""
            SELECT kind, connection_id, channel_account_id FROM meta_questions
            WHERE tenant_id = :t AND id = :q AND answered_at IS NULL AND taken_at IS NULL
              AND not_before <= now() FOR UPDATE SKIP LOCKED
            """),
            ids,
        ).one_or_none()
        if row is None:
            return None
        if _somebody_asks(conn, tenant_id, row.connection_id):
            # Two answers at once could be stored in the wrong order. The next pass brings it back.
            conn.execute(
                text("""
                UPDATE meta_questions SET handed_out_at = NULL WHERE tenant_id = :t AND id = :q
                """),
                ids,
            )
            return None
        place = _place(conn, tenant_id, row.connection_id, row.channel_account_id)
        if place is None:
            _close(conn, tenant_id, question_id, "interrupted")
            return None
        if row.kind == "register" and _tries(conn, tenant_id, row.channel_account_id) >= MOST_TRIES:
            _close(conn, tenant_id, question_id, TOO_MANY_TRIES)
            return None
        try:
            held = held_by(conn, tenant_id, row.connection_id, keys)
            pin = pin_of(conn, tenant_id, question_id, keys) if row.kind == "register" else None
        except NoCredential:
            store_try(conn, tenant_id, row.connection_id, "no_secret")
            _close(conn, tenant_id, question_id, "no_secret")
            return None
        renewing = begin(conn, tenant_id, held) if row.kind == "renew" else None
        if row.kind == "renew" and renewing is None:
            _close(conn, tenant_id, question_id, "changed")
            return None
        taken_at = conn.execute(
            text("""
            UPDATE meta_questions SET taken_at = now(), sealed_pin = NULL, pin_key_id = NULL
            WHERE tenant_id = :t AND id = :q RETURNING taken_at
            """),
            ids,
        ).scalar_one()
        about = AskedAbout(
            connection_id=row.connection_id,
            whatsapp_account_id=place.whatsapp_account_id,
            waba_id=place.waba_id,
            decides=place.decides,
            lists=place.lists,
            app_secret_id=held.app_secret_id,
            token_id=held.token_id,
            token_secret_id=held.token_secret_id,
        )
        return Question(
            question_id, row.kind, taken_at, about, place.meta_app_id, held,
            row.channel_account_id, place.number, pin, renewing,
        )  # fmt: skip


def _somebody_asks(conn: Connection, tenant_id: TenantId, connection_id: int) -> bool:
    """One question at a time for each connection. The lock ends with the caller's step."""
    conn.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended('meta:connection:' || :c, 0))"),
        {"c": str(connection_id)},
    )
    return bool(
        conn.scalar(
            text("""
            SELECT EXISTS (
                SELECT FROM meta_questions
                WHERE tenant_id = :t AND connection_id = :c AND answered_at IS NULL
                  AND taken_at > now() - make_interval(secs => :taken))
            """),
            {"t": tenant_id, "c": connection_id, "taken": TAKEN_FOR_S},
        )
    )


@dataclass(frozen=True)
class _Place:
    whatsapp_account_id: int
    waba_id: str
    decides: bool
    lists: bool
    meta_app_id: str
    number: str | None


def _place(
    conn: Connection, tenant_id: TenantId, connection_id: int, number_id: int | None
) -> _Place | None:
    """Q7. None if nobody is asked about it now."""
    row = conn.execute(
        text("""
        SELECT w.id, w.waba_id, c.for_sending AND w.confirmed_by IS NOT NULL AS decides,
               c.for_sending OR w.confirmed_by IS NULL AS lists,
               a.meta_app_id, n.external_id
        FROM whatsapp_connections c
        JOIN tenants t ON t.id = c.tenant_id AND t.status = 'active'
        JOIN whatsapp_accounts w ON w.tenant_id = c.tenant_id AND w.id = c.whatsapp_account_id
         AND w.suspended_at IS NULL
        JOIN meta_apps a ON a.id = c.app_id AND a.enabled
        JOIN meta_app_access x ON x.tenant_id = c.tenant_id AND x.app_id = c.app_id
         AND x.ended_at IS NULL
        LEFT JOIN channel_accounts n ON n.tenant_id = c.tenant_id AND n.id = :n
         AND n.whatsapp_account_id = w.id AND n.status <> 'disconnected'
        WHERE c.tenant_id = :t AND c.id = :c AND c.ended_at IS NULL
        """),
        {"t": tenant_id, "c": connection_id, "n": number_id},
    ).one_or_none()
    if row is None or (number_id is not None and row.external_id is None):
        return None
    return _Place(row.id, row.waba_id, row.decides, row.lists, row.meta_app_id, row.external_id)


def _tries(conn: Connection, tenant_id: TenantId, number_id: int) -> int:
    """R3: whatever became of them."""
    return int(
        conn.execute(
            text("""
            SELECT count(*) FROM meta_questions
            WHERE tenant_id = :t AND channel_account_id = :n AND kind = 'register'
              AND taken_at > now() - make_interval(hours => :hours)
            """),
            {"t": tenant_id, "n": number_id, "hours": TRIES_COUNT_FOR_H},
        ).scalar_one()
    )


def _store(conn: Connection, tenant_id: TenantId, question: Question, answer: Answer) -> None:
    with tenant_transaction(conn, tenant_id):
        mine = conn.execute(
            text("""
            SELECT not_before > taken_at AS again FROM meta_questions
            WHERE tenant_id = :t AND id = :q AND taken_at = :taken AND answered_at IS NULL
            FOR UPDATE
            """),
            {"t": tenant_id, "q": question.id, "taken": question.taken_at},
        ).one_or_none()
        if mine is None:
            return  # It took too long, and was closed (Q4).
        code = answer.code
        details: tuple[str, ...] = ()
        about = question.about
        if isinstance(answer, Renewal):
            current = _still_true(conn, tenant_id, about)
            code = finish(conn, tenant_id, question.held, answer, current=current)
        elif isinstance(answer, TemplatesAnswer):
            if not _still_true(conn, tenant_id, about):
                code = "changed"
            elif answer.templates is not None:
                store_templates(conn, tenant_id, about, answer.templates, answer.complete)
        elif question.kind == "connection":
            details = answer.details
            if _still_true(conn, tenant_id, about):
                store_answer(conn, tenant_id, about, answer)
            else:
                code = "changed"
        elif question.number_id is not None and code == "ok":
            record(conn, tenant_id, "channel_number.registered", "channel_number",
                   question.number_id)  # fmt: skip
        _close(conn, tenant_id, question.id, code, details, again=mine.again)
        if question.kind == "templates":
            if code == "changed":
                ask(conn, tenant_id, about.connection_id, "templates", at_once=True)
            elif code in _ABOUT_OUR_ACCESS:
                ask(conn, tenant_id, about.connection_id, "connection")
        elif question.kind == "renew" and code == "ok":
            # What Meta said was about the former value.
            for connection_id in users_of(conn, tenant_id, about.token_id):
                ask(conn, tenant_id, connection_id, "connection", at_once=True)
        elif question.kind == "renew":
            ask(conn, tenant_id, about.connection_id, "connection")
        elif question.kind != "connection" or code == "changed":
            # Its answer shows what has become of it (C4, R4, Q3).
            ask(conn, tenant_id, about.connection_id, "connection", at_once=True)


def _still_true(conn: Connection, tenant_id: TenantId, about: AskedAbout) -> bool:
    """Q3: both secrets and the account's ID are those that were asked with."""
    return bool(
        conn.scalar(
            text("""
            SELECT EXISTS (
                SELECT FROM whatsapp_connections c
                JOIN whatsapp_accounts w
                  ON w.tenant_id = c.tenant_id AND w.id = c.whatsapp_account_id AND w.waba_id = :w
                JOIN vault_secrets v ON v.tenant_id = c.tenant_id AND v.token_id = c.token_id
                 AND v.id = :s AND v.ended_at IS NULL
                JOIN vault_secrets a ON a.app_id = c.app_id AND a.id = :a
                 AND a.ended_at IS NULL AND a.valid_until IS NULL
                WHERE c.tenant_id = :t AND c.id = :c AND c.ended_at IS NULL)
            """),
            {"t": tenant_id, "c": about.connection_id, "w": about.waba_id,
             "s": about.token_secret_id, "a": about.app_secret_id},
        )
    )  # fmt: skip


def _close(
    conn: Connection,
    tenant_id: TenantId,
    question_id: int,
    code: str,
    details: tuple[str, ...] = (),
    *,
    again: bool = False,
) -> None:
    ids = {"t": tenant_id, "q": question_id}
    conn.execute(
        text(f"""
        UPDATE meta_questions SET {_CLOSED}, code = :code, details = :details
        WHERE tenant_id = :t AND id = :q
        """),
        {**ids, "code": code, "details": list(details)},
    )
    if again:
        conn.execute(
            text(f"UPDATE meta_questions SET {_OPEN_AGAIN} WHERE tenant_id = :t AND id = :q"), ids
        )
