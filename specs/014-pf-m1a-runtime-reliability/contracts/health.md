# Contract: `/health` additions

**Milestone**: PF-M1a · **Requirements**: FR-611…FR-618 · **Decisions**: D-PF-09…D-PF-12, D-PF-21
**Amends**: `specs/001-m0-foundation/contracts/openapi.yaml`, additively and with a dated note. The four M0 components,
the aggregation rule and `/health/live` are unchanged.

## §1. New components

### `scheduler` (required)

```json
{
  "status": "ok",
  "required": true,
  "detail": "holder 3f2a… alive, 0 jobs",
  "scheduler": {
    "heartbeat_age_s": 3,
    "holder": "3f2a…",
    "jobs": {"retention_purge": {"interval_s": 86400, "last_dispatch_age_s": 4210}}
  }
}
```

| Condition | Status |
|---|---|
| No heartbeat key, `heartbeat_age_s > stale_s`, or `ai:scheduler:lease` is not held by the heartbeat's `holder` | `down` (HTTP 503) |
| A job is **late**: `last_dispatch_age_s > interval_s + late_grace_s`, or it has never been dispatched and `now − holder_since > late_grace_s` | `degraded` (HTTP 503); `detail` names the late jobs |
| Otherwise, including zero jobs | `ok` |

- `stale_s`, `late_grace_s` and `holder_since` are read from the heartbeat (`data-model.md` §1). The defaults are
  30 s and 600 s.
- A restart does not make a job late: the claims and `last_dispatch` survive, and a due job is dispatched on the
  new holder's first cycle (research D-PF-09).
- **Amended 2026-12-13 (review):** the lease rule. A graceful stop shows `down` at once, not after `stale_s`, and a
  handover to a standby shows `down` until the standby's next cycle (≤ one cycle). After a crash, `down` comes when
  the lease expires (TTL, 20 s), sooner than `stale_s`.

### `queues` (optional)

*Amended by CM-M1 (2026-12-26): two more queues, `channel_inbound` and `channel_outbound`, and a further optional component,
`messaging`, with counts and ages only (020 `contracts/messaging-core.md` H).*

*Amended by PF-M4a (2026-12-27): one more optional component, `ingress`: the public webhook service (021 `contracts/ingress.md` H).*

```json
{
  "status": "degraded",
  "required": false,
  "detail": "dead letters in default",
  "queues": {
    "default": {"waiting": 0, "delayed": 0, "oldest_waiting_age_s": null, "dead_letters": 2},
    "moderation_attention": {"waiting": 0, "delayed": 0, "oldest_waiting_age_s": null, "dead_letters": 0},
    "moderation_classify": {"waiting": 1, "delayed": 0, "oldest_waiting_age_s": 4, "dead_letters": 0}
  }
}
```

The status is `degraded` when any `dead_letters > 0` or any `oldest_waiting_age_s > HEALTH_QUEUE_OLDEST_DEGRADED_S`
(900 s by default); otherwise `ok`.

### `gateway_state` (optional)

```json
{
  "status": "ok",
  "required": false,
  "detail": "",
  "gateway_state": {
    "open_breakers": [],
    "lanes": {"llm": {"held": true, "age_s": 6}, "embed": {"held": false, "age_s": null}}
  }
}
```

The status is `degraded` when `open_breakers` is non-empty or any lane `age_s > 2 × GATEWAY_CALL_TIMEOUT_S`.
`age_s` is `null` when the lane is free or its `since` key does not match the current holder.

## §2. Changed component

`telegram_ingestion.ingestion` gains `oldest_pending_update_age_s` (integer seconds, or `null` when nothing is
pending). Every other field, its status rules and `required: false` are unchanged.

## §3. Rules for all additions

- **H1** Each new probe runs under the existing 1 s cap. A timeout or an exception reports `down` with a reason, never
  an HTTP error.
- **H2** New fields carry only counts, ages and the names of queues, jobs, profiles and lanes. They never carry text,
  chat titles, user ids or credentials.
- **H3** `ComponentReport` gains three optional declared fields, `scheduler`, `queues` and `gateway_state`. They must
  be declared, because the model silently drops undeclared ones (D-TG-32).
- **H4** `/health` stays internal. nginx still exposes only `/health/live`.
- **H5** Overall verdict: `aggregate` is unchanged. `scheduler` takes part in it as a required component, while
  `queues`, `gateway_state`, `model_runtime` and `telegram_ingestion` do not.

## §4. Guidance for PF-M0-E2's monitor (A5)

The external dead-man ping is sent only when all of these hold:
1. `/health` answers HTTP 200 (overall `ok`, scheduler alive);
2. `components.telegram_ingestion.ingestion.stood_down` is false;
3. `components.telegram_ingestion.ingestion.seconds_since_last_poll` ≤ 120.

A missed ping alerts the operator within the monitor's window. Five minutes is the target (A5).

**Amended by PF-M3.2 (2026-12-24).** The panel's System health screen applies conditions 2 and 3 as well, with the same 120 seconds
(018 `contracts/system-health.md` H3). `/health` itself does not change. A change to these limits changes both.
