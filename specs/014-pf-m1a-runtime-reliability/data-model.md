# Data model: PF-M1a — Runtime reliability, part a

**No schema change and no migration (FR-630).** PF-M1a adds Redis keys, settings and one constant. Everything in Redis
here can be lost and is rebuilt on the next cycle (R-1).

## §1. Redis keys

| Key | Type, TTL | Written by | Read by | Value |
|---|---|---|---|---|
| `ai:scheduler:lease` | string, `PX SCHEDULER_LEASE_TTL_S` | the holder: claim, renew each cycle, release | the scheduler's standbys; `/health` `scheduler` (compared with the heartbeat's `holder`, 2026-12-13) | the holder's token (uuid hex) |
| `ai:scheduler:job:{name}:claim` | string, `PX interval_s × 1000` | the holder, before each dispatch; deleted by compare-and-`DEL` if the send fails | the scheduler | the holder's token |
| `ai:scheduler:heartbeat` | string, `EX SCHEDULER_HEARTBEAT_STALE_S` | the holder, every cycle | `/health` `scheduler` | JSON: `{"ts": epoch_s, "holder": token, "holder_since": epoch_s, "host": str, "pid": int, "cycle_s": float, "stale_s": int, "late_grace_s": int, "jobs": {name: interval_s}}` |
| `ai:scheduler:last_dispatch` | hash, no TTL | the holder, after each successful send | `/health` `scheduler` | field = job name, value = epoch seconds |
| `ai:gw:lane:{name}:since` | string, `PX` = the lane's lease TTL, extended on renew | `Lane.acquire` and `Lane._renew` | `/health` `gateway_state` | `"{token}\|{epoch_ms}"`; trusted only while `{token}` equals `ai:gw:lane:{name}:lease` |

**Amended by PF-M6b (2026-12-13)**. [The job claim](../015-pf-m6b-retention-engine/contracts/scheduler-amendment.md)
uses `ai:scheduler:job:{name}:claim:{k}` with `k = floor(now / interval_s)`. Its TTL is the time remaining in
window k plus one interval, rounded up to milliseconds.

**Read only** (owned by others, never written here):
- `dramatiq:{q}`, `dramatiq:{q}.msgs`, `dramatiq:{q}.DQ` and `dramatiq:{q}.XQ` (Dramatiq 2.2.1);
- `ai:gw:breaker:{profile_id}:open_until` (M1);
- `ai:gw:lane:{name}:lease` (M1).

**Database reads** (no writes):
- `model_profiles (id, name)` for open breakers;
- `telegram_updates` with `min(received_at)` where `processed_at IS NULL`, for the oldest pending update.

## §2. Settings

| Setting | Type, default | Read by | Validation |
|---|---|---|---|
| `SCHEDULER_CYCLE_S` | int, 5 | `ai-scheduler` | 1 ≤ cycle ≤ 10 |
| `SCHEDULER_LEASE_TTL_S` | int, 20 | `ai-scheduler` | ≥ 3 × cycle |
| `SCHEDULER_HEARTBEAT_STALE_S` | int, 30 | `ai-scheduler`; `/health` reads it from the heartbeat | ≥ lease TTL |
| `SCHEDULER_LATE_GRACE_S` | int, 600 | `ai-scheduler`; `/health` reads it from the heartbeat | ≥ max(120, lease TTL + cycle) |
| `HEALTH_QUEUE_OLDEST_DEGRADED_S` | int, 900 | `/health` `queues` | ≥ 60 |
| `API_DOCS_ENABLED` | bool, false | `ai-api` | — |
| `GATEWAY_MAX_RETRIES`, `GATEWAY_RETRY_BASE_S`, `GATEWAY_PROFILE_CACHE_TTL_S` | unchanged (2, 0.5, 30) | now wired (D-PF-15) | unchanged |

## §3. Code-level entities

- **`JobSpec`**, a frozen dataclass:
  - `name: str` (unique, `[a-z0-9_]+`);
  - `interval_s: float` (≥ `SCHEDULER_CYCLE_S`). Production intervals are whole seconds; tests use sub-second
    values;
  - `send: Callable[[], object]`, usually an actor's `.send` (its return value is ignored).
- **`validate_registry(jobs, cycle_s)`**: a pure function. It raises one error naming the first bad entry.
- **`DECLARED_QUEUES`**: `("default", "moderation_attention", "moderation_classify")` in `app/infrastructure/queue.py`.
- **`OUTSIDE_CONSUMERS`**: the settings-audit allowlist (research D-PF-14). It lives in the test.

## §4. State of one scheduler instance

```
           start
             │
             ▼
   ┌──── STANDBY ◄──────────── lease lost (renew returned 0) ───┐
   │   each cycle: try SET lease NX PX                          │
   │         │ won                                              │
   │         ▼                                                  │
   │     HOLDER ── each cycle: renew lease → write heartbeat ───┘
   │         │      → for each due job: claim → send → record
   │         │                  (send failed → release claim)
   │         ▼
   └──── SIGTERM: release lease (compare-and-DEL) → exit 0
```
