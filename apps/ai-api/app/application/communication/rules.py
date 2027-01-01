"""The rules at the moment a reply leaves (CM-M1-A5, CM-M2; specs/020 contracts/messaging-policy.md,
specs/023 contracts/sending.md R, D). Asked before the upload of a file and again before the message
(D-CM-55), always in the step that takes the reply.
"""

from __future__ import annotations

import json
from dataclasses import asdict

from sqlalchemy import Connection, Row, text

from app.domain.communication.files import KINDS
from app.domain.communication.policy import (
    MOST_TO_ONE_PERSON,
    ONE_PERSON_S,
    OTHER_ACCOUNT,
    REPLACED,
    VERSION_2,
    SendFactsV2,
    Verdict,
    decide_v2,
)
from app.domain.communication.sending import WAITS_FOR_H
from app.domain.communication.templates import template_fits
from app.domain.platform.tenancy import TenantId

# D2. How long a reply waits for its place among the people that may be written to first.
LIMIT_PAUSE_S = 600


def may_leave(conn: Connection, tenant_id: TenantId, outbound_id: int) -> SendFactsV2 | None:
    """Asks the rules and records what they said: the facts, if they allow it. Otherwise the reply
    is refused here, or waits. The caller has locked it, and holds the organisation's context."""
    scope = {"t": tenant_id, "o": outbound_id}
    row = conn.execute(
        _FACTS,
        {**scope, "pair_s": ONE_PERSON_S, "hours": WAITS_FOR_H, "replaced": REPLACED,
         "elsewhere": OTHER_ACCOUNT},
    ).one()  # fmt: skip
    facts = _facts(row)
    verdict = decide_v2(facts)
    _record(conn, scope, facts, verdict)
    if verdict.answer == "allow":
        return facts
    if verdict.answer == "defer":
        rule = verdict.rules[0]
        pause = _pair_pause(conn, scope) if rule == "PAIR_RATE" else LIMIT_PAUSE_S
        wait(conn, tenant_id, outbound_id, rule, pause)
    else:
        finish(conn, tenant_id, outbound_id, "blocked", verdict.rules[0])
    return None


def finish(
    conn: Connection, tenant_id: TenantId, outbound_id: int, state: str, error: str | None
) -> None:
    conn.execute(
        text("""
        UPDATE outbound_messages SET send_state = :state, error_code = :error, finished_at = now(),
            waiting_rule = NULL, waiting_since = NULL, upload_claimed_at = NULL
        WHERE tenant_id = :t AND id = :o
        """),
        {"t": tenant_id, "o": outbound_id, "state": state, "error": error},
    )


def wait(
    conn: Connection,
    tenant_id: TenantId,
    outbound_id: int,
    rule: str,
    pause_s: float,
    *,
    error: str | None = None,
    tried: bool = False,
) -> None:
    """D1, D3. The reply stays where it is in its conversation, and what it waits for is no try of
    it: `tried` takes one back. After 24 hours there is no more waiting."""
    conn.execute(
        text("""
        UPDATE outbound_messages o SET
            send_state = CASE WHEN late THEN 'blocked' ELSE 'queued' END,
            error_code = CASE WHEN late THEN :rule ELSE :error END,
            waiting_rule = CASE WHEN NOT late THEN :rule END,
            waiting_since = CASE WHEN NOT late THEN coalesce(o.waiting_since, now()) END,
            not_before = now() + make_interval(secs => :pause),
            dispatched_at = NULL, upload_claimed_at = NULL,
            attempts = greatest(0, o.attempts - :tried),
            finished_at = CASE WHEN late THEN now() END
        FROM (
            SELECT coalesce(waiting_since < now() - make_interval(hours => :hours), false) AS late
            FROM outbound_messages WHERE tenant_id = :t AND id = :o) w
        WHERE o.tenant_id = :t AND o.id = :o AND o.send_state IN ('queued', 'sending')
        """),
        {"t": tenant_id, "o": outbound_id, "rule": rule, "pause": pause_s, "error": error,
         "tried": int(tried), "hours": WAITS_FOR_H},
    )  # fmt: skip


def _record(
    conn: Connection, scope: dict[str, int], facts: SendFactsV2, verdict: Verdict
) -> None:
    """D4: while a reply waits, the same "wait" is written down once."""
    conn.execute(
        text("""
        INSERT INTO policy_decisions (tenant_id, outbound_message_id, policy_version, verdict,
                                      rule_codes, facts)
        SELECT :t, :o, :version, :verdict, CAST(:rules AS text[]), CAST(:facts AS jsonb)
        WHERE :verdict <> 'defer' OR NOT EXISTS (
            SELECT FROM (SELECT verdict, rule_codes FROM policy_decisions
                         WHERE tenant_id = :t AND outbound_message_id = :o
                         ORDER BY id DESC LIMIT 1) last
            WHERE last.verdict = 'defer' AND last.rule_codes = CAST(:rules AS text[]))
        """),
        {**scope, "version": VERSION_2, "verdict": verdict.answer, "rules": list(verdict.rules),
         "facts": json.dumps(asdict(facts))},
    )  # fmt: skip


def _facts(row: Row[tuple[object, ...]]) -> SendFactsV2:
    """Whether a template has its values is worked out here, so no value is among the facts (F2)."""
    known = dict(row._mapping)
    components, params, mime = (known.pop(name) for name in ("components", "params", "mime"))
    file = KINDS[mime].shown_as if mime in KINDS else mime
    fits = components is not None and template_fits(components, params or {}, file)
    return SendFactsV2(**known, template_fits=fits)


def _pair_pause(conn: Connection, scope: dict[str, int]) -> float:
    """D2: until the 45th message from the end is old enough."""
    pause = conn.scalar(
        text(f"""
        WITH {_PERSON}
        SELECT extract(epoch FROM claimed_at + make_interval(secs => :pair_s) - now())
        FROM to_person ORDER BY claimed_at DESC OFFSET :most - 1 LIMIT 1
        """),
        {**scope, "pair_s": ONE_PERSON_S, "most": MOST_TO_ONE_PERSON},
    )
    return max(float(pause or 0), 1.0)


# P6: what went to the same person from the same number a moment ago, through whichever of their
# threads. What Meta refused did not count there either.
_PERSON = """
    person AS (
        SELECT i.contact_id, o.channel_account_id FROM outbound_messages o
        JOIN conversations c ON c.tenant_id = o.tenant_id AND c.id = o.conversation_id
        JOIN channel_threads t ON t.tenant_id = c.tenant_id AND t.id = c.thread_id
        JOIN contact_identities i ON i.tenant_id = t.tenant_id AND i.id = t.contact_identity_id
        WHERE o.tenant_id = :t AND o.id = :o
    ), to_person AS (
        SELECT s.claimed_at FROM person p
        JOIN contact_identities i ON i.tenant_id = :t AND i.contact_id = p.contact_id
        JOIN channel_threads t ON t.tenant_id = :t AND t.contact_identity_id = i.id
                              AND t.channel_account_id = p.channel_account_id
        JOIN conversations c ON c.tenant_id = :t AND c.thread_id = t.id
        JOIN outbound_messages s ON s.tenant_id = :t AND s.conversation_id = c.id
        WHERE s.id <> :o AND s.send_state IN ('sending', 'accepted', 'unknown')
          AND s.claimed_at > now() - make_interval(secs => :pair_s)
    )"""

# P8: whom this organisation has written to first in the last 24 hours, over all its numbers.
_PEOPLE = """
    people AS (
        SELECT DISTINCT i.contact_id FROM outbound_messages s
        JOIN conversations c ON c.tenant_id = s.tenant_id AND c.id = s.conversation_id
        JOIN channel_threads t ON t.tenant_id = c.tenant_id AND t.id = c.thread_id
        JOIN contact_identities i ON i.tenant_id = t.tenant_id AND i.id = t.contact_identity_id
        WHERE s.tenant_id = :t AND s.outside_window AND s.id <> :o
          AND s.claimed_at > now() - interval '24 hours'
          AND s.send_state IN ('sending', 'accepted', 'unknown')
    )"""

# F1. One query, so that all facts are of the same moment.
_FACTS = text(f"""
    WITH {_PERSON}, {_PEOPLE}
    SELECT a.provider, a.status AS account_status, a.sending_enabled, o.kind, o.origin, o.purpose,
           w.is_open AS window_open,
           EXISTS (SELECT FROM messages m
                   WHERE m.tenant_id = o.tenant_id AND m.conversation_id = o.conversation_id
                     AND m.direction = 'in' AND m.kind <> 'reaction') AS customer_wrote,
           coalesce(own.action = 'opt_in', false) AS opted_in,
           coalesce(own.action = 'opt_out', false) AS opted_out,
           coalesce(service.action = 'opt_out', false) AS stopped,
           service.action IS NOT DISTINCT FROM 'opt_out' AND EXISTS (
               SELECT FROM messages m
               JOIN conversations mc ON mc.tenant_id = m.tenant_id AND mc.id = m.conversation_id
               WHERE m.tenant_id = o.tenant_id AND mc.thread_id = c.thread_id
                 AND m.direction = 'in' AND m.kind <> 'reaction'
                 AND m.provider_ts > service.occurred_at) AS wrote_since_stop,
           -- 023 S6: the one confirmation belongs to the thread where the stop came. In every
           -- other one it counts as sent.
           CASE WHEN service.action = 'opt_out' AND NOT EXISTS (
               SELECT FROM contact_consents k
               WHERE k.tenant_id = o.tenant_id AND k.contact_id = i.contact_id
                 AND k.channel_account_id = o.channel_account_id AND k.purpose = 'service'
                 AND k.action = 'opt_out' AND k.occurred_at = service.occurred_at) THEN 1
           ELSE (
               SELECT count(*) FROM outbound_messages s
               JOIN conversations sc ON sc.tenant_id = s.tenant_id AND sc.id = s.conversation_id
               WHERE s.tenant_id = o.tenant_id AND sc.thread_id = c.thread_id AND s.id <> o.id
                 AND s.origin = 'system'
                 AND s.send_state NOT IN ('rejected', 'blocked', 'cancelled')
                 AND service.action = 'opt_out' AND s.created_at >= service.occurred_at)
           END AS confirmations_since_stop,
           a.provider <> 'whatsapp_cloud' OR coalesce(
               r.account_in_use AND r.account_confirmed AND r.number_confirmed, false
           ) AS account_usable,
           coalesce(r.account_blocked OR r.number_blocked, false) AS meta_blocked,
           CASE WHEN m.whatsapp_account_id <> a.whatsapp_account_id THEN :elsewhere
                WHEN m.replaced_at IS NOT NULL THEN :replaced ELSE m.status END AS template_status,
           m.category AS template_category, m.components, o.template_params AS params,
           o.media_mime_type AS mime, n.quality, n.people_limit,
           (SELECT count(*) FROM to_person) AS sent_270s,
           CASE WHEN w.is_open OR n.people_limit IS NULL THEN 0
                ELSE (SELECT count(*) FROM people) END AS people_24h,
           CASE WHEN w.is_open OR n.people_limit IS NULL THEN false
                ELSE i.contact_id IN (SELECT contact_id FROM people) END AS person_counted,
           coalesce(o.waiting_since < now() - make_interval(hours => :hours), false) AS waited_out
    FROM outbound_messages o
    JOIN channel_accounts a ON a.tenant_id = o.tenant_id AND a.id = o.channel_account_id
    JOIN conversations c ON c.tenant_id = o.tenant_id AND c.id = o.conversation_id
    JOIN channel_thread_window w ON w.tenant_id = c.tenant_id AND w.thread_id = c.thread_id
    JOIN channel_threads t ON t.tenant_id = c.tenant_id AND t.id = c.thread_id
    JOIN contact_identities i ON i.tenant_id = t.tenant_id AND i.id = t.contact_identity_id
    LEFT JOIN channel_readiness r ON r.tenant_id = a.tenant_id AND r.channel_account_id = a.id
    LEFT JOIN meta_numbers n ON n.tenant_id = a.tenant_id
     AND n.whatsapp_account_id = a.whatsapp_account_id AND n.external_id = a.external_id
    LEFT JOIN message_templates m ON m.tenant_id = o.tenant_id AND m.id = o.message_template_id
    -- A stop holds for the whole organisation (023 receiving.md S5).
    LEFT JOIN LATERAL contact_consent_state(o.tenant_id, i.contact_id, o.channel_account_id) own
      ON own.purpose = o.purpose
    LEFT JOIN LATERAL contact_consent_state(o.tenant_id, i.contact_id, o.channel_account_id) service
      ON service.purpose = 'service'
    WHERE o.tenant_id = :t AND o.id = :o
""")
