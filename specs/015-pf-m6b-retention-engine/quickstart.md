# Quickstart: PF-M6b — Automated retention

Every step is the operator's except where marked "agent". Git is the operator's (constitution IV).

## §0 — Once per development cluster (agent)

`make retention-role` runs `infra/postgres/retention-role.sql` as `POSTGRES_USER` in `injaz_ai` and
`injaz_ai_test`. It creates the NOLOGIN `ai_retention` and grants the migrator membership and the role's schema
rights. It is idempotent. A fresh volume gets the same from `initdb`. `make migrate` and `make check` stop with a
message pointing here until it has run.

## §1 — Development smoke (agent, after `make check` is green)

1. `make migrate`, then `make retention-status`. It shows three classes:
   - `telegram_message_text` and `telegram_member_names`: archive, enabled;
   - `telegram_update_payloads`: purge, not approved, not confirmed, not enabled, not runnable.
2. `make retention-dry-run CLASS=telegram_update_payloads` prints a count per verdict, and the counts sum to
   `telegram_updates`' rows. Time it, for research §2's risk row.
3. Run the job once, now: `docker compose exec ai-worker python -c "from app.workers.main import _retention;
   _retention.run_retention.send()"`. Import through `app.workers.main`, which sets `REDIS_URL`'s broker first;
   importing the actor module alone binds it to dramatiq's default broker on `localhost` (2026-12-14). The `ai-worker` logs show one line per class and verdict, and
   `not_runnable` for the payload class. Then check:
   - `SELECT count(*) FROM purge_events` is 0;
   - a checksum of `original_text`, `normalized_text`, `username`, `display_name` and `payload`, taken before and
     after, is unchanged.
4. Window alignment: `make health` shows `retention_daily` among the scheduler's jobs, with a last dispatch at or
   after the most recent 00:00 UTC.
5. Record the results in `research.md` §3.

## §2 — Before deploying (operator)

1. **Create the role in production, once**, before the deploy that runs `0014`:
   ```bash
   scripts/prod/retention-role.sh      # runs infra/postgres/retention-role.sql as POSTGRES_USER on POSTGRES_DB
   ```
   It prints `ai_retention ready`. Running it again changes nothing.
2. Nothing to set in `.env`. `RETENTION_BATCH_SIZE` and `RETENTION_MAX_BATCHES_PER_RUN` have defaults.

## §3 — Deploy and check (operator)

1. Deploy with `scripts/prod/deploy.sh`. It dumps the database, then migrates to `0014`.
2. `scripts/prod/dc --profile tools run --rm migrate python -m app.scripts.retention status` shows the three
   classes as in §1.1.
3. **SC-701, before and after the first night.** Run step (a) once before 00:00 UTC and step (b) the next morning.
   Both steps are read-only.

   > **Amended 2026-12-16 (T741).** The first version compared whole-table checksums and expected them to match.
   > Production does not stand still between the two runs:
   > - new messages and members arrive;
   > - members edit messages, and the edit overwrites the stored text;
   > - ingestion refreshes `username` and `display_name` from each update.
   >
   > On 2026-12-15/16 the names checksum moved because 307 members were active overnight, while nothing was purged.
   > The check now compares only the rows that existed at step (a), one row at a time, and explains each change.

   **What counts as what:**

   | Change between (a) and (b) | Verdict |
   |---|---|
   | A row whose id is above (a)'s highest id | New row. Ignored. |
   | A message whose `edited_at` is after (a) | A member's edit. Legitimate. |
   | A member whose `last_seen_at` is after (a) | Identity refreshed by ingestion. Legitimate. |
   | A value removed through `purge_content()` | Authorized only for a purge class you approved and confirmed (§4). It sets the class's marker and writes a `purge_events` row. **In PF-M6b, none.** |
   | Any other changed row, or a row missing at (b) | **Not explained.** Stop. Run `retention pause` for every class, keep both files and investigate. |

   **(a) Before 00:00 UTC.** From the repo root on your Mac, write the snapshot to a local file. It holds ids and
   md5 hashes, never text or names. Delete both files once the check is done.
   ```bash
   PSQL='cd /var/www/injazedu-ai/repo && scripts/prod/dc exec -T -e PGOPTIONS="-c default_transaction_read_only=on" postgres psql -U postgres -d injaz_ai -At -F,'
   SNAPSHOT_SQL="SELECT 'at', now();
   SELECT 'p', (SELECT count(*) FROM telegram_updates WHERE payload IS NULL),
               (SELECT count(*) FROM telegram_updates WHERE payload_purged_at IS NOT NULL),
               (SELECT count(*) FROM telegram_messages WHERE text_purged_at IS NOT NULL),
               (SELECT count(*) FROM telegram_users WHERE identity_purged_at IS NOT NULL),
               (SELECT count(*) FROM purge_events);
   SELECT 'm', id, md5(coalesce(original_text,'') || '|' || coalesce(normalized_text,'')) FROM telegram_messages ORDER BY id;
   SELECT 'u', id, md5(coalesce(username,'') || '|' || coalesce(display_name,'')) FROM telegram_users ORDER BY id;"
   echo "$SNAPSHOT_SQL" | ssh sambo@84.46.248.13 "$PSQL" > retention-before.csv
   grep -E '^(at|p),' retention-before.csv
   ```
   The `p` line lists five counts: NULL payloads, the three purge markers, and `purge_events`. **In PF-M6b all
   five are 0.** Once you switch a purge class on, they grow only by the counts of the runs you confirmed.

   **(b) The next morning.** Use the same shell, or define `PSQL` and `SNAPSHOT_SQL` again, then:
   ```bash
   echo "$SNAPSHOT_SQL" | ssh sambo@84.46.248.13 "$PSQL" > retention-after.csv
   grep -E '^(at|p),' retention-after.csv           # the p line must equal the one from (a)
   awk -F, 'NR==FNR { if ($1=="m" || $1=="u") a[$1","$2]=$3; next }
            ($1","$2) in a { if (a[$1","$2] != $3) print $1, $2; delete a[$1","$2] }
            END { for (k in a) { split(k, p, ","); print p[1], p[2], "missing" } }' \
       retention-before.csv retention-after.csv > retention-changed.txt
   wc -l < retention-changed.txt                    # 0: nothing changed, done
   grep -c missing retention-changed.txt            # must be 0: rows are never deleted
   ```
   If rows changed, explain them against (a)'s time:
   ```bash
   AT=$(awk -F, '$1=="at" {print $2}' retention-before.csv)
   M_IDS=$(awk '$1=="m" && NF==2 {print $2}' retention-changed.txt | paste -sd, -)
   U_IDS=$(awk '$1=="u" && NF==2 {print $2}' retention-changed.txt | paste -sd, -)
   ssh sambo@84.46.248.13 "$PSQL" <<SQL
   SELECT 'messages', count(*) AS changed,
          count(*) FILTER (WHERE edited_at > '$AT') AS edited_by_member,
          count(*) FILTER (WHERE text_purged_at IS NOT NULL) AS purge_marked,
          count(*) FILTER (WHERE NOT coalesce(edited_at > '$AT', false) AND text_purged_at IS NULL) AS not_explained
     FROM telegram_messages WHERE id IN (${M_IDS:-0});
   SELECT 'members', count(*) AS changed,
          count(*) FILTER (WHERE last_seen_at > '$AT') AS refreshed_by_ingestion,
          count(*) FILTER (WHERE identity_purged_at IS NOT NULL) AS purge_marked,
          count(*) FILTER (WHERE NOT coalesce(last_seen_at > '$AT', false) AND identity_purged_at IS NULL) AS not_explained
     FROM telegram_users WHERE id IN (${U_IDS:-0});
   SQL
   ```
   **Pass:**
   - the `p` line is unchanged;
   - nothing is `missing`;
   - `purge_marked` and `not_explained` are 0 on both lines.

   A re-derivation you ran yourself (`rederive_chat.py`) also rewrites stored text. Run neither between (a) and (b).
   Then delete `retention-before.csv`, `retention-after.csv` and `retention-changed.txt`.
4. **SC-710 (ISS-57).** Run this read-only check the next morning. Expect **0** sent, unfinalized alerts
   whose last render still shows an expired or removed excerpt. Use the worker's
   `MODERATION_TEXT_RETENTION_DAYS` in place of `90` if it differs from the default.

   As in `application/moderation/alerting.py`, the subject supplies both the chat and the anchor message
   number. Chat alerts have no excerpt. U4 uses the anchor's send time and treats either purge marker
   as removal. The query returns only a count.

   ```sql
   WITH subjects AS (
       SELECT 'attention_item' AS subject_type, id AS subject_id,
              telegram_chat_id, telegram_message_id
         FROM attention_items
       UNION ALL
       SELECT 'incident', id, telegram_chat_id, telegram_message_id
         FROM moderation_incidents
   )
   SELECT count(*) AS stale_alert_excerpts
     FROM alerts a
     JOIN subjects s ON s.subject_type = a.subject_type AND s.subject_id = a.subject_id
     JOIN telegram_messages m ON m.telegram_chat_id = s.telegram_chat_id
                             AND m.message_id = s.telegram_message_id
     LEFT JOIN telegram_updates u ON u.id = m.source_update_id
    WHERE a.delivery_status = 'sent'
      AND a.final_at IS NULL
      AND a.rendered_state @> '{"excerpt": true}'::jsonb
      AND (m.sent_at <= now() - 90 * interval '24 hours'
           OR m.text_purged_at IS NOT NULL
           OR u.payload_purged_at IS NOT NULL);
   ```
5. The next morning, the `ai-worker` logs show `retention_class` lines from about 00:00 UTC (03:00 Riyadh).
   `/health`'s `scheduler` is `ok`.

## §4 — Switching on a purge class later (operator; not in PF-M6b)

This is for row 6 after PF-M6-E10 is verified (PF-M6-O4), and for every later purge class (R-11, MTD-20):

1. `retention status`: read the class's exact scope and its hash.
2. `retention approve CLASS --by <name>`.
3. `retention dry-run CLASS`: review the `due` count and the kept counts by reason.
4. `retention confirm CLASS --by <name> --expect <due count>`. If the count moved since step 3, it refuses; dry-run
   again.
5. `retention enable CLASS`. The next 00:00 UTC run purges in batches. `purge_events` records each call.

To pause: `retention pause CLASS`. A purged value can be recovered only from an older backup.

## §5 — Rollback

- **Pause** any class: `retention pause CLASS`. Nothing purges in PF-M6b anyway.
- **Code**: redeploy the previous commit. `0014` may stay in place, because the previous code ignores the new
  objects. The payload column is nullable, but nothing nulls it.
- **Schema**: `alembic downgrade 0013`. It refuses while any payload is purged. In PF-M6b none is. Otherwise it
  removes every `0014` object and gives `telegram_updates` back exactly `0013`'s privileges and NOT NULL (SC-711).
  The role `ai_retention` stays; it is cluster-wide and holds nothing on any table afterwards.
