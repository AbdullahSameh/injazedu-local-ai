# Contract: the scheduler (`ai-scheduler`)

**Milestone**: PF-M1a · **Requirements**: FR-601…FR-610 · **Decisions**: D-PF-01…D-PF-08

## S. Shape

- **S1** One composition root, `app/scheduler_main.py`, runs one asyncio loop. It imports nothing from moderation in
  PF-M1a.
- **S2** The registry is a tuple of `JobSpec` built in `app/scheduler_main.py`. **In PF-M1a it is empty.** Adding an
  entry is a code change in the milestone that owns the job (PF-M6b first).
  **2026-12-14 (FR-705)** PF-M6b adds `retention_daily` every 86,400 seconds.
  **2026-12-25 (019 FR-1103)** DE-M1a adds `label_rounds` every 60 seconds.
  **2026-12-26 (020 FR-1202)** CM-M1 adds `channel_dispatch` every 5 seconds. Its `send` sends nothing while the last one
  still waits (a Redis mark of 60 seconds).
- **S3** The scheduler's only store is Redis. It never opens a database connection, never runs a job body and never
  writes domain data.

## L. The lease

- **L1** A cycle in STANDBY tries `SET ai:scheduler:lease <token> NX PX <SCHEDULER_LEASE_TTL_S × 1000>`.
- **L2** A cycle in HOLDER renews by compare-and-`PEXPIRE`. A renewal that returns 0 means the lease was lost: the
  instance returns to STANDBY in that cycle and dispatches nothing.
- **L3** Exit releases by compare-and-`DEL` on every path, including SIGTERM and an unhandled error.
- **L4** A standby takes over within `SCHEDULER_LEASE_TTL_S + SCHEDULER_CYCLE_S` of the holder's death (≤ 25 s by
  default).

## C. One holder cycle

- **C1** Renew the lease (L2).
- **C2** Write the heartbeat (`data-model.md` §1) with `EX SCHEDULER_HEARTBEAT_STALE_S`. It includes `holder_since`
  (when this instance won the lease) and the thresholds `stale_s` and `late_grace_s`.
- **C3** For each job, in registry order:
  1. `SET ai:scheduler:job:{name}:claim <token> NX PX <interval_s × 1000>`. Milliseconds let tests use
     sub-second intervals; production intervals are whole seconds;
  2. if it is won, call `send()`;
  3. on success, `HSET ai:scheduler:last_dispatch {name} <now>`;
  4. on failure, compare-and-`DEL` the claim and log at WARNING with `actor={name}`.
  **Amended by PF-M6b (2026-12-13)**. [A1–A4](../../015-pf-m6b-retention-engine/contracts/scheduler-amendment.md)
  key the claim by aligned window and release only that window's claim after a failed send.
- **C4** A failure in one job never skips the jobs after it, the heartbeat or the next cycle.
- **C5** A Redis error anywhere in the cycle is logged. The loop sleeps one cycle, doubling up to 30 s while errors
  continue, and resumes. The process does not exit.

## G. Guarantees

- **G1** At most one successful `send()` per job per interval, across any number of instances and any lease handover
  (the claim).
  **Amended by PF-M6b (2026-12-13)**. [G1 and G1a](../../015-pf-m6b-retention-engine/contracts/scheduler-amendment.md)
  apply this limit per aligned window, including across handovers and clock skew below one interval.
- **G2** While a healthy holder runs, a job is sent within `interval_s + cycle_s` of its previous send.
- **G3** Stopping every scheduler instance stops nothing that runs today. The moderation tick stays in the poller
  (FR-610).

## V. Startup validation (exit 1 with a message naming the item)

- **V1** The settings rules in `data-model.md` §2, including 1 ≤ cycle ≤ 10 and the grace bound.
- **V2** Job names are unique and match `[a-z0-9_]+`.
- **V3** Each `interval_s ≥ SCHEDULER_CYCLE_S`.

## N. Never

- **N1** Never dispatch without holding both the lease (in this cycle) and the job's claim.
- **N2** Never log a payload, an argument or message text. A log line carries only `actor` (the job name) and a reason.
- **N3** Never import `app.{domain,application}.moderation` or `app.workers.tasks.moderation` outside
  `app/scheduler_main.py`.
- **N4** Never require Telegram credentials or a model runtime to start.
