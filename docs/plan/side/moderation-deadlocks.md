# Moderation tasks end in a database deadlock every day

**Status:** found on 2026-12-27 while reading production for CM-M1's next-day check. Not fixed, not urgent. It waits for an operator
decision.

## What happens

- Postgres's log in production has `deadlock detected` on **every day since 2026-11-11**, when the log starts: between 1 and 36 a day, 4 on
  2026-12-26. CM-M1 did not cause it, and it did not grow with CM-M1.
- The three of 2026-12-26 that reached the worker's log: `sweep_unjudged_bursts` twice, `evaluate_attention` once. Both open an item through
  `open_item()` (`apps/ai-api/app/application/moderation/attention.py`).
- **Nothing is lost:** Dramatiq runs the task again after some seconds, and no failed task is left. The cost is a late judgement by seconds, and
  an error line in the log.

## What it looks like

Two tasks work on the same group at the same time. One holds the group's lock (`chat_lock`) and waits for a row of `telegram_messages`; the
other holds that row and waits for the lock. The likely place is a task that locks message rows **before** it takes `chat_lock`, as the
sweep does with `FOR UPDATE SKIP LOCKED`. This is a reading of three log entries, not yet a proof.

## Next step, when wanted

1. Reproduce it with a test: two sessions, the sweep and `evaluate_attention`, on one group.
2. Let every path take `chat_lock` first and the rows after it.
3. Check: the test, `make check`, and a day of production without the line.
