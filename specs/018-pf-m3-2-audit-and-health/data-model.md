# Data Model: PF-M3.2 (a) — revision `0017`

**Spec**: [spec.md](spec.md) · **Decisions**: [research.md](research.md) D-PF-83…D-PF-95

`0017_audit_view_and_system_health.py`, `down_revision = "0016"`. It only adds: one table, one permission. No function, no
trigger, no GRANT. The draft was tried on `injaz_ai_test` as each real role, and rolled back (F46).

## 1. `system_health` (platform-level)

One row per part of the system, for the present only. The API writes it, and the panel reads it.

| Column | Type | Rule |
|---|---|---|
| `part` | `text` PK | `CHECK (part ~ '^[a-z_]+$')`. The parts are listed in `contracts/system-health.md` H1 |
| `state` | `text NOT NULL` | `CHECK (state IN ('working', 'unknown', 'attention', 'stopped'))` |
| `notes` | `jsonb NOT NULL DEFAULT '[]'` | `CHECK (jsonb_typeof(notes) = 'array')`. Codes with numbers (H4) |
| `since` | `timestamptz NOT NULL` | The first check that gave the present state |
| `checked_at` | `timestamptz NOT NULL` | The check that wrote the row. All rows of one check have the same value |
| `fresh_until` | `timestamptz NOT NULL` | `checked_at` + 3 × the interval. The panel compares it with the database's clock |

`CONSTRAINT ck_health_times CHECK (since <= checked_at AND checked_at < fresh_until)`

No index but the primary key: the table has eight rows.

**The write** is one statement for all parts, in one transaction, with the database's `now()`:

```sql
INSERT INTO system_health AS h (part, state, notes, since, checked_at, fresh_until)
VALUES (:part, :state, :notes, now(), now(), now() + make_interval(secs => :fresh_s)), …
ON CONFLICT (part) DO UPDATE SET
  since       = CASE WHEN h.state = excluded.state THEN h.since ELSE excluded.checked_at END,
  state       = excluded.state,
  notes       = excluded.notes,
  checked_at  = excluded.checked_at,
  fresh_until = excluded.fresh_until;
```

**The read** takes the rows of the newest check only. A part that a later version drops therefore disappears from the
screen, although nobody may delete its row.

## 2. The permission `audit.view`

| Table | Row |
|---|---|
| `capabilities` | `key 'audit.view'`, `label 'See the audit history'`, `is_governance true`, `registered_by 'PF-M3.2'`, `sort_order 220`, `group_label 'Management'`, `feature_key NULL` |
| `capability_roles` | `('audit.view', 'admin', default_granted true)` |
| `tenant_role_capabilities` | one row for each organisation's role with `template = 'admin'` |

This follows 017 `data-model.md` §4's rule for a later permission. New organisations receive it from `tenant_started()`,
which copies `capability_roles`. The Owner needs no row, because the view gives it everything.

## 3. Privileges

The migrator's default ACL gives both runtime roles SELECT, INSERT, UPDATE and DELETE on a new table. `0017` takes back:

```sql
REVOKE DELETE, TRUNCATE                 ON system_health FROM ai_app;
REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON system_health FROM ai_control;
```

| | SELECT | INSERT | UPDATE | DELETE | TRUNCATE |
|---|---|---|---|---|---|
| `ai_app` | ✓ | ✓ | ✓ | — | — |
| `ai_control` | ✓ | — | — | — | — |

`audit_events` keeps its privileges from `0015`: both roles may read and insert, and neither may change or delete.

## 4. Audit vocabulary (amends 017 `data-model.md` §15)

| Action | Tenant | Actor | Subject | Metadata |
|---|---|---|---|---|
| `user.created` | NULL | user, or system for `app:seed-admin` | user | `{}` |
| `user.updated` | NULL | user, or system for `app:seed-admin` | user | `{"name", "email"}`: which ones changed, as booleans |

`user.updated` is written only when one of the two changed. `password.changed` stays as it is, and `app:seed-admin` now writes
it too when it sets the password of an existing account.

## 5. Conformance (016 G1)

- `system_health` joins `PLATFORM_TABLES` in `tests/support/conformance.py`. MTD-04 carries a dated note.
- Its text and JSON columns hold fixed codes and numbers, so there is nothing to register for retention.

## 6. Downgrade to `0016`

1. Delete `audit.view` from `tenant_role_capabilities`, `capability_roles` and `capabilities`, in that order. This also takes
   it out of any custom role.
2. Drop `system_health`.

Audit events written meanwhile stay. `0016` has no screen that reads them.
`tests/support/schema.py::drop_tenancy_objects` gains `DROP TABLE IF EXISTS system_health`.

## 7. Settings and Redis

- **`HEALTH_RECORD_INTERVAL_S`** (`ai-api`): default 30. 0 turns the recorder off. Otherwise 10 to 300, checked at
  start-up. It is passed by `infra/docker-compose.yml` with its default and documented in `.env.example`.
- **`ai:worker:heartbeat:{host}:{pid}`** gains `"queues": [names]` once the worker has booted. The key, its life and its other
  fields do not change.
