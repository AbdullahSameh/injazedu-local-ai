# Contract amendment: the scheduler's claims are aligned to windows

**Amends**: `specs/014-pf-m1a-runtime-reliability/contracts/scheduler.md` C3 and G1, and `spec.md` SC-601. Each gets
a dated "Amended by PF-M6b (2026-12-13)" note. **Decision**: D-PF-31. **Origin**: T647's first open item.

## A. Windows

- **A1** A job's windows are `[k·interval_s, (k+1)·interval_s)` on the Unix epoch, for `k = floor(now /
  interval_s)`. A daily job's window starts at 00:00 UTC.
- **A2** C3.1 becomes: `SET ai:scheduler:job:{name}:claim:{k} <token> NX PX <ms left in window k + interval_s ×
  1000>`.
- **A3** C3.4 releases window k's key, by compare-and-`DEL`, after a failed send, so the next cycle in the same
  window retries.
- **A4** C3.2, C3.3, C4 and C5 are unchanged.

## G. Guarantees (replacing G1, adding G1a)

- **G1** At most one successful send per job per window, across any number of instances, lease handovers, and
  clock skew below one interval between Redis and the scheduler.
- **G1a** While a healthy holder runs, each window gets its send within one cycle of the window's start. After a
  restart inside a window, it comes on the first holder cycle.
- **G2** (lateness, FR-611a) is unchanged: a job is late once its last successful dispatch is older than
  `interval_s + SCHEDULER_LATE_GRACE_S`.

## SC-601 (reworded)

Over 30 consecutive windows with two scheduler instances running, every registered job is dispatched exactly once
per window (test).
