<!-- SPECKIT START -->
Active feature: **CM-M3 — The unified inbox** (`specs/024-cm-m3-unified-inbox/`), branch `cm-m3/unified-inbox` (created on 2026-12-31 at the operator's request, from
`cm-m2/whatsapp-channel`; only the operator commits). Step 7 of the platform order (master plan §4.7, §4.9): CM-M2, CM-M3, PF-M6a, the pilot on InjazEdu (CM-M4), CM-M8a (notifications and campaigns, for any
company), PF-M5, then a second organisation (Labbik).

> **Status (2027-01-02): spec, plan and tasks are approved. Groups 1 to 10 are built (T1701–T1746; `research.md` §8). Next: group 11.** No iPhone was tried (F177).
> - **`0023` is whole, and development is at it.** It is deployed nowhere, so it may still be changed: then empty the test database (`pytest tests/integration/test_migrations.py`), and take development down to `0022` with the old image first.
> - **A stop that the customer made ends only by a later message of theirs** (D-CM-115). `contact_consent_history` says who stopped and how; `contact_consent_state` is its last line.
> - **Every act of the inbox runs through `InboxRules`** (lock, permissions now, whose it is). A Livewire part asks for its permission itself and stands in `AccessMap::PARTS`.
> - **No error text of the database reaches a log, in the whole panel** (`DatabaseError`, D-CM-118): it holds what somebody typed.
> - **One area: `make test PATHS=tests/platform` and `make test-php FILTER=Inbox`.** Each run makes its databases fresh, so none depends on the run before. `make check` runs Python and PHP in four processes each.
> - **A test takes its Redis address from `tests/support/redis_db.py`** and its database from `TEST_DATABASE_URL`, never a fixed one. Redis database 0 is development's and is refused.
> - **A PHP test that plants many rows counts them** (`test_count`, as `manyTalks()` does): Postgres may believe that the tables are empty, and then a query does not end (F197).
> - **Built group by group** (`tasks.md`, "Groups", 1 to 15), so that a session's limit never ends it in the middle. Build only the group that the operator names, end it with `make check` green, tick its boxes, write the evidence into
>   `research.md` §8, bring this line up to date, and stop.
> - **The open tests of groups 7 to 15 were cut** (operator, 2027-01-01): `tasks.md` names the reason of each. No drill on the server; a short smoke and the pilot's real times instead (D-CM-131, D-CM-132).
> - CM-M2 is merged into `main` (`b4bcdd0`, PR #39) and not deployed yet. A fix from its phone tests is taken over into this branch first; revision `0023` stands on `0022`.

Read first for CM-M3:
- `spec.md`: FR-1601…FR-1657, SC-1601…SC-1613, EC-1…EC-14. The plan of record is the communication plan's §8 and §15 CM-M3.
- `plan.md` (seven steps, one deploy), `research.md` (F166–F197, D-CM-83…D-CM-149), `data-model.md` (revision `0023`, all rights), `tasks.md` (T1701–T1776) and `quickstart.md`.
- `contracts/inbox-page.md` (P, F, C, E, K, M, Q, H, W, N, L), with every English and Arabic string, `contracts/working-together.md` (H, S, T, G, Z, C, Q, O, R, N, L), `contracts/files.md` (V, R, M, U, N, L) and
  `contracts/news-and-load.md` (Q, J, X, D, G, N, L).

In one line: **a team reads and answers WhatsApp messages on one page; one person has a conversation at a time; and no new call to Meta is made.**
- **Who has a conversation** is the view `conversation_holder`, never `assignee_user_id`. Somebody who left, or may no longer reply, has none.
- **`reply_to_conversation` takes and stores in one step;** `ReplyService` is its only caller in PHP.
- **Whether a reply could leave now, and which, is `ReplyWay`** (D-CM-139). The page draws by it, `InboxService` asks it again, and the sender's rules (`policy_v2`) decide in the end.
- **The panel's login may do one thing to a reply:** "waiting" → "cancelled", held by a trigger. Who may is decided in `cancel_outbound`; only `InboxService` calls it.
- **The page asks `/inbox/news` every 4 seconds** and draws only what changed. What is typed stays in the browser.
- **An act of the page** is a method of `InboxConversation` that calls `InboxService` and answers `{why, says, goesTo}`. The script keeps the text and the number of its request until `why` is null.
- **A file is what its first bytes say** (`ShownFile`; `ReplyFile` is for what we send). Opening a marked document is recorded before its first byte.

Previous active feature: **CM-M2 — WhatsApp, for real** (`specs/023-cm-m2-whatsapp-channel/`), branch `cm-m2/whatsapp-channel`.

> **Status (2026-12-31): built, and tried in development with Meta's test number; merged as `b4bcdd0` (PR #39, 2027-01-01), not deployed.** Open: a phone that was silent for a day (T1557), the stops with a phone (T1611) and
> the operator's steps (T1603–T1609). The independent review (T1601) is done, §10.13. Evidence is in `research.md` §10. The Meta app "Communication Lab Dev" and its WhatsApp account in development are real: never delete them.
> - **An app must be published in Meta,** or no message of a phone arrives. A business that is only not verified blocks nothing (D-CM-77).
> - **The drill of PF-M4b passed on 2026-12-31,** so our own rule no longer holds back a real app secret in production. It is entered after the deploy of CM-M2 (T1609).
> - `WEBHOOK_BASE_URL` in development's `.env` is the address of an ngrok window (`quickstart.md` §1). A new window may have a new address, which then goes into `.env` and into Meta.
> - One deploy after all steps, with a new service `ai-media` and one nginx step for uploads to the panel (`06-panel-uploads.sh`).

Read first for CM-M2:
- `spec.md`: FR-1501…FR-1566, SC-1501…SC-1517, EC-1…EC-14. The plan of record is the communication plan's §15 CM-M2.
- `plan.md` (seven steps, one deploy), `research.md` (F129–F165, D-CM-23…D-CM-65), `data-model.md` (revision `0022`, all rights), `tasks.md`
  (T1501–T1611) and `quickstart.md`.
- `contracts/asking-meta.md` (G, Q, A, B, C, R, T, M, N, L), `contracts/receiving.md` (P, I, S, W, F, X, N, L), `contracts/sending.md` (O, U, M, E, R, D, N,
  L) and `contracts/channels-panel.md` (P, A, C, D, R, H, S, W, N, L), with every English and Arabic string.

In one line: **Meta itself confirms an account; a message and its file reach the right person's conversation; a reply leaves at most once and within
WhatsApp's rules; and a lost access is noticed and ended by the system.**
- **Every question to Meta is a row** (`meta_questions`): the panel or a job adds it, the worker asks. News is only a reason to ask; the answer decides.
- **Only `app/providers/channels/whatsapp_cloud/` calls Meta.** No address of a call is ever logged: two of Meta's calls carry secrets in it.
- **"Paused" is a person's, "blocked" is Meta's.** Neither changes the other.
- **A phone number never joins two WhatsApp IDs,** and a stop holds for the whole organisation (`contact_consent_state`).
- **A stop of offers is not a stop of everything** (`stops.py`, `keywords_v2`, D-CM-81). A bare "STOP" stops offers and asks once. No stop button is ever added to a template by itself.
- **The rules are asked before the upload and again before the message.** 1, 131000 and silence are "unknown", never sent again. "Wait" is no try.
- **No automatic test calls Meta:** `tests/support/scripted_meta.py` plays it, and `tests/support/no_network.py` refuses every other computer and fails the
  test that tried (D-CM-76).

Previous active feature: **PF-M4b — Channels, Meta apps and encrypted secrets** (`specs/022-pf-m4b-channels-and-secrets/`), branch
`pf-m4b/channels-and-secrets` (created by the operator). Step 6b of the platform order, before CM-M2.

> **Status (2026-12-31): live in production, with no app and no account; closed.** Merged as `093f527` (PR #38) and deployed alone (`0020 → 0021`) on
> 2026-12-29. The short drill passed on 2026-12-31. T1401–T1488 are done; evidence in `research.md` §8…§12. The real values (O3 (b)) come after CM-M2's deploy.
> - Labbik has its own Meta business, so its own Meta app (G23). No Telegram moderation for it now (G24).
> - **A confirmed account belongs to its organisation for ever** (D-PF-161): triggers refuse any change of its organisation, ID and confirmation, and its
>   deletion, for every login. It is suspended and resumed. After a mistake: `quickstart.md` §8, by hand. An own app is locked the same way (D-PF-162).
> - **A part is one place of a delivery** (business account and number), with one part in the whole system (D-PF-153…155).
> - **No global rule for an ID that nobody has checked:** an App ID is unique among the apps that are on and the platform's, a WhatsApp number's ID
>   only within its organisation (D-PF-159). A super admin confirms the account ID that was shown to them (D-PF-160).
> - **An organisation with its own app can sign anything,** so a delivery has limits and is sorted in a step of its own (D-PF-157). CM-M2 must add
>   limits per app, and Meta's own check of the account, before receiving is unlocked: communication plan, "What CM-M2 finds in PF-M4b".
> - `make vault-keys CMD="prepare|create|status|rotate <reader>|new <reader>"` in development; `scripts/prod/vault-keys.sh` on the server.
> - Python's communication tests empty the vault's tables; `make check` seeds them again for PHP.
> - **Rollback:** downgrade to `0020` with the current image first (`quickstart.md` §4). Refused once an app, account or delivery exists.

Read first for PF-M4b:
- `spec.md`: FR-1401…FR-1446, SC-1401…SC-1415, EC-1…EC-14. The plan of record is the master plan's §14.4 (E5, E9…E16) and §4.7.
- `plan.md` (eight steps, one deploy), `research.md` (F91–F119, D-PF-118…D-PF-162), `data-model.md` (revision `0021`, all rights), `tasks.md`
  and `quickstart.md`.
- `contracts/vault.md` (K, S, O, C, E, R, B, N, L), `contracts/webhook-addresses.md` (A, W, V, D, T, H, X, Q, G, B, N, L),
  `contracts/deliveries.md` (P, F, D, C, T, U, N, L) and `contracts/channels-panel.md` (P, A, C, S, R, H, T, N, L), with every English and
  Arabic string.

In one line: **an owner connects their WhatsApp in the panel, through a shared Meta app or their own; a secret goes in and never comes out; and
each organisation gets only its own part of a delivery.**
- **The panel seals, one service opens.** `App\Support\Vault` and `app/infrastructure/vault.py` are the only places. The panel has no key and may only
  add a sealed value.
- **The signature proves the app, not the organisation.** A part counts only if its account is connected to the app that signed it
  (`resolve_delivery_part`).
- **An account counts only when it is confirmed and not suspended,** and its numbers follow it through a foreign key (`in_use`, `account_in_use`).
- **Receiving and sending are locked by rights in the database** until CM-M2. No call to Meta in this milestone.
- **A typed secret is in no answer, state, session, cache, log, error or history.** The verify token is shown once.

Previous active feature: **PF-M4a — The public webhook address and the media store** (`specs/021-pf-m4a-public-ingress/`), suggested branch
`pf-m4a/public-ingress` (the operator creates it). Step 6 of the platform order, before CM-M2.

> **Status (2026-12-28): live in production, with no channel open; closed.** Merged as `c385296` (PR #35) and deployed alone (`0019 → 0020`);
> `https://hooks.injazedu.co` answers. Evidence in `research.md` §4. The second drill
> passed the target that the operator approved on 2026-12-27: 99 % within 1 second, all within 5, nothing lost (D-PF-117, `research.md`
> §4.12). T1301–T1348 are done; the search in nginx's logs and the next-day check were good (§4.13). The real secrets (O3) come with CM-M2.
> - `scripts/check_communication.sh` has two more rules: B7 (what the service may load) and B8 (what its log calls may name).
> - `make check-ingress-logs` proves with the real image, nginx and Postgres that no secret reaches a log. Run it after every change of
>   the service, its two nginx files or its role.
> - `make ingress-role` creates the login on the running Postgres; `0020` refuses without it. Postgres is never restarted for it.
> - Start containers from a clean shell: exported test variables (`REDIS_URL`, …) win over `.env`.

Read first for PF-M4a:
- `spec.md`: FR-1301…FR-1332, SC-1301…SC-1315. The plan of record is the master plan's §14.4 (E1, E3, E6, E7, E8).
- `plan.md` (six steps, one deploy), `research.md` (F75–F90, D-PF-96…D-PF-117), `data-model.md` (revision `0020`, one GRANT),
  `tasks.md` (T1301–T1348) and `quickstart.md`.
- `contracts/ingress.md` (W, V, D, S, X, Q, H, T, G, B, N, L) and `contracts/media-store.md` (K, P, R, N, L).

In one line: **a small public service stores signed deliveries and can do nothing else; files are kept apart per organisation; both stay
closed until CM-M2 and CM-M3.**
- **200 only after the commit;** any failure is 503, because Meta sends again for up to 7 days.
- **`ai_ingress` may only add** four columns of `inbound_events`, so `record_inbound()` may use neither `RETURNING` nor a conflict target.
- **A channel is open only while its secret files exist.** The service does not load `Settings` and never uses Redis.
- **nginx keeps no error log for this hostname,** and its access log names no query: the verify token is in the query (F77, F85).
- **The drill on the server has a guard** (contract G) that stops it at fixed limits. They can only be made stricter.
- **The download route says no to everyone** until CM-M3 gives `MessageAttachmentPolicy::download` its permission.

Previous active feature: **CM-M1 — The messaging core, with a fake channel** (`specs/020-cm-m1-messaging-core/`), suggested branch
`cm-m1/messaging-core` (the operator creates it). Step 5 of the platform order, the first WhatsApp step.

> **Status (2026-12-26): live in production.** Merged as `4140e59` (PR #34) and deployed alone (`0018 → 0019`), with nothing switched
> on. T1201–T1247 are done; evidence in `research.md` §4. The check after the first nightly count was good (§4.4).
> - The operator approved the data model, the wording of P1–P14, the stop and start words and EC-1…EC-15 on 2026-12-26, and changed
>   EC-3: **no consent steps beyond what Meta and the law require.** An agent replies freely within 24 hours; a follow-up of the
>   customer's own request needs no recorded consent; marketing always does (`research.md` F74).
> - **Check 6** (`scripts/check_communication.sh`) guards the boundary and the log calls. `policy_v1` is pinned by a hash: a changed
>   rule is `policy_v2`.
> - A new message-bearing table joins `tests/communication/conftest.py::TABLES`. Those tests commit, and empty the tables afterwards.
> - **Rollback:** downgrade to `0018` with the current image first (`quickstart.md` §3). Refused once customer data exists.

Read first for CM-M1:
- `spec.md`: FR-1201…FR-1238, SC-1201…SC-1214. The plan of record is `docs/plan/communication/omnichannel-communication-plan.md` §15.
- `plan.md` (seven steps, one deploy), `research.md` (F60–F74, D-CM-01…D-CM-22), `data-model.md` (revision `0019`), `tasks.md`
  (T1201–T1247) and `quickstart.md`.
- `contracts/messaging-core.md` (A, I, D, P, C, O, S, B, H, N, L) and `contracts/messaging-policy.md` (F, R, V, K, N, L).

In one line: **a customer's message is stored once, a reply leaves at most once and only if the rules allow it, and stop means
stop; all of it proven with a fake channel, so nothing is sent.**
- **Postgres is the work list.** A dispatcher runs every 5 seconds; Dramatiq never retries these tasks.
- **One caller of a channel:** `app/application/communication/sending.py`, after an `allow` recorded in the step that took the reply. An
  unknown outcome is never sent again.
- **Changes of a conversation are SQL functions,** shared by the panel and the workers. The 24 hours have one definition, the view
  `channel_thread_window`.
- **Communication and moderation import nothing from each other;** `app/workers/tasks/channels.py` joins them.
- **The fake channel is test code.** The application's list of channels is empty until CM-M2.

Previous active feature: **DE-M1a — Labelling page and sampler** (`specs/019-de-m1a-labelling/`), branch `de-m1a/labelling` (created
by the operator, 2026-12-25). Step 4 of the platform order, before CM-M1, limited to about 5 working days.

> **Status (2026-12-25): live in production; closed.** Merged as `75e8d1b` (PR #32) and deployed
> alone (`0017 → 0018`). T1101…T1143 are done or closed; evidence in `research.md` §4.
> - **T1140:** closed by the operator (2026-12-25). Step 7 (settle a disagreement) was accepted as tested, not seen in the
>   panel (`research.md` §4.4).
> - **No labelling in production for now** (operator, 2026-12-25): the WhatsApp work (CM-M1) comes first. The guide and G16 are
>   approved. The first round stays open as DE-M0-O2 and O4 in the decision plan, and DE-M1b needs it.
> - **The guide's text is in two places,** the runbook and `LabellingGuide.php`. A change to it needs a new `VERSION` and a new
>   pinned hash in `LabellingGuideTest`.
> - `ai_control` can only read the drawn tables, so PHP tests use the temporary copies in `SeedsLabelRounds`.
> - **Rollback:** Platform › Features › Labelling, off. `0018`'s downgrade refuses while a label exists.

Read first for DE-M1a:
- `spec.md`: FR-1101…FR-1135, SC-1101…SC-1115. The plan of record is `docs/plan/intelligence/ai-decision-engine-plan.md` §13.
- `plan.md` (six steps, one deploy), `research.md` (F51–F59, D-DE-01…D-DE-15), `data-model.md` (revision `0018`), `tasks.md`
  (T1101–T1143) and `quickstart.md`.
- `contracts/sampling.md` (R, F, S, A, C, J, N, L) and `contracts/labelling.md` (X, B, Q, V, D, E, N, L), with every English and
  Arabic string.

In one line: **people label a fair sample of real bursts in the panel, without any hint of what the system did.**
- **The labelling page is blind by its queries:** `LabelBurst` is its only reader of text, and no query of the page may name an
  item, incident, classification, judgement or stratum table.
- **Python draws, PHP shows.** The panel inserts a round; the job `label_rounds` draws it. Strata, shares and bursts are never
  computed in PHP.
- **Labels are append-only and hold no text.** N and n are stored once, per stratum and week.
- **Moderation is only read.** The `labelling` packages import nothing from moderation; `app/workers/tasks/labelling.py` joins them.

Previous active feature: **PF-M3.2 (a) — Audit history and system health in the panel** (`specs/018-pf-m3-2-audit-and-health/`),
branch `pf-m3.2/audit-and-health` (created by the operator, 2026-12-24). It follows step 3a of the platform order, before DE-M1a.

> **Status (2026-12-25): live in production; closed.** Merged as `681ab83` (PR #30) and deployed alone
> (`0016 → 0017`). T1001–T1037 are done; evidence in `research.md` §4.
> - **Rollback:** never just redeploy the old revision; downgrade to `0016` with the current image first (`quickstart.md` §3).
> - The Python suite puts tasks in development's Redis, and they end as failed tasks there (`research.md` §4.3).
> - EC-2, as the operator changed it: a part that cannot be checked (the workers, scheduler and queues while Redis is down)
>   is `unknown`, never `stopped`.
> - `ai_control` can only read `system_health`, so PHP tests use the temporary copy in `SeedsSystemHealth`. `make check` runs
>   PHP's Feature suite only: a test in `tests/Unit` never runs there.
> - F50: a worker's heartbeat now survives a Redis restart.

Read first for PF-M3.2:
- `plan.md` (six steps, one deploy) and `spec.md`: FR-1001…FR-1030, SC-1001…SC-1015. The plan of record is
  `docs/plan/platform/side/pf-m3-2-audit-and-health.md`; its part (b) comes after CM-M1.
- `research.md` (F42–F50, D-PF-83…D-PF-95), `data-model.md` (revision `0017`) and `quickstart.md`.
- `contracts/audit-history.md` (G, W, S, F, E, N, L) and `contracts/system-health.md` (H, R, W, V, N, L), with every
  English and Arabic string.

In one line: **the super admin sees who changed what and whether every part works; an owner sees their own organisation's
history only.**
- **Health is judged once, in Python** (`judge()`, `settle()`), by a recorder in `ai-api` that writes `system_health`. The
  panel only shows it. `/health` keeps its answers.
- **Notes are codes with numbers:** never a group title, an address or an error text.
- **Every audit action needs a sentence** in `AuditSentence`, or the build fails.
- **`AuditEvent` has no tenant scope.** An organisation's history reads it only through `forOrganisation()`. On Platform
  screens, `TenantRole` and `TenantMembership` need Filament's scope removed (F44).
- `audit.view` is a management permission. `0017` has REVOKEs only.

Previous active feature: **PF-M3.1 — One panel, custom roles and security settings** (`specs/017-pf-m3-1-one-panel-roles/`),
branch `pf-m3.1/one-panel-roles` (created 2026-12-20 at the operator's request). Step 3a of the platform order, before
DE-M1a and CM-M1.

> **Status (2026-12-23): live in production; only T970 is open.** Merged as `93f0f5f` (PR #28) and deployed together with
> PF-M3 (`0014 → 0016`). T901–T969 are done; evidence in `research.md` §4.
> - **T970 (operator):** switch on email codes in production, then consider raising the super admin minimum (ISS-25).
> - **Rollback:** never just redeploy the old revision; downgrade to `0014` with the current image first (`quickstart.md` §5).
> - The "Amended by PF-M3.1" notes in the platform plans and in 016's `contracts/tenancy.md` describe what the PF-M3 notes
>   below became. The dev `ai-control` container was rebuilt on 2026-12-21; development is at `0016` with a super admin and
>   mail through Mailpit.
> - Project rule **R-12** (master plan §5.5): a feature ships with its controls in the panel, and every spec carries a
>   Controls table.
> - **Query budget** (`PanelQueryBudgetTest`): at most twelve queries per page above the old panel, none per row. A new
>   index screen that reads per row fails it.
> - After a Python run, PHP tests need the synthetic tenants back: `make check` seeds them.

Read first for PF-M3.1:
- `specs/017-pf-m3-1-one-panel-roles/plan.md`: the implementation order (eight steps, one deploy at the end) and the file list. `tasks.md`: T901–T970.
- `spec.md`: FR-901…FR-956, SC-901…SC-916, the operator's D1–D10, and EC-1…EC-7 (approved 2026-12-20). The plan of record is
  `docs/plan/platform/side/pf-m3-1-one-panel-roles-security.md`.
- `research.md` (F28–F41, D-PF-61…D-PF-82) and `data-model.md` (revision `0016`, the audit vocabulary).
- `contracts/panel-access.md` (A, X, R, B, P, F, K, N, L) and `contracts/sign-in-security.md` (S, M, N, L).
- `quickstart.md`: the smoke, the joint deploy, mail, break-glass and rollback.

In one line: **everyone works in one panel at `/admin`, sees only what their organisation and role allow, and the super
admin controls organisations, roles, features and sign-in security from the screen.**
- **One way to ask "may they?":** `Gate::before` → `OrganisationAccess`: the view `tenant_member_capabilities`, then the
  feature switch, then InjazEdu only for moderation. No open organisation means no.
- **A new screen, action or public page method needs a permission,** or the access walk fails (contract X2).
- **Roles are rows** (`tenant_roles`, `tenant_role_capabilities`; no row means not granted). `tenant_memberships.role` is filled
  by a trigger and never read.
- **A new organisation is completed, and a real one refused, by triggers on `tenants`,** whatever the route.
- **Sign-in rules live in `SignInSecurity` alone.** A session remembers the method it passed and is compared by level.
- **One mail only:** `SecurityCode`. A mailer that leads to `log` is refused.
- `0016` has one GRANT (`tenants`, to `ai_control`) and no definer function.

Previous active feature: **PF-M3 — Tenancy and identity foundation** (`specs/016-pf-m3-tenancy-identity/`), branch
`pf-m3/tenancy-identity` (created 2026-12-16 at the operator's request). Step 3 of the platform order.

> **Status (2026-12-23): live in production with PF-M3.1, which replaces parts of it.** T801–T861 are done.
> - `tests/platform/test_figure_snapshot_0015.py` (C-2) and `AdminPanelUnchangedTest` (C-10) guard "moderation and
>   `/admin` unchanged". A new `/admin` screen or route updates that test's lists.
> - Guards:
>   - `tests/support/conformance.py` checks every new table; its legacy allowlist is frozen at `0014`. A new text
>     or JSON column needs a `retention_classes` row or a kept-list entry with a reason;
>   - check 5 (`scripts/check_tenant_context.sh`) allows `set_config(` and `app.tenant_id` only in the one helper
>     per language, and requires `tenant_id` first on new actors;
>   - a new screen, actor, key or path adds its case to `test_leakage_application.py` / `LeakageApplicationTest.php`
>     (G3).
> - Still true: `App\Support\Audit::record()` is the only PHP writer of `audit_events`; sign-in goes through
>   `App\Filament\Auth\Login` with per-account throttling in `App\Support\SignInThrottle`; the commands `app:mfa-reset` and
>   `app:sign-in-unlock` have the `make` targets `mfa-reset` and `sign-in-unlock`; `app:tenant-owner` and `app:tenant-member`
>   remain.
> - Filament's tenancy observer attaches every new `TenantMembership` to the current panel tenant. Test fixtures
>   save with `withoutEvents()`, and the service refuses a re-pointed row.
> - Every drop-to-empty test helper calls `tests/support/schema.py::drop_tenancy_objects` before
>   `drop_retention_objects`.
> - `make check` seeds the synthetic tenants `leakage-two` and `leakage-suspended` and the test-only permission
>   `test_probe.use` for PHP. Downgrade tests take the `without_php_tenant` fixture, because `0015`'s downgrade refuses
>   while any tenant other than 1 exists.
> - **Replaced by PF-M3.1:** the `/inbox` panel (now `/admin/{organisation}`), the Role permissions page (now Roles),
>   `RolePermissionService`, `MembershipService`'s fixed three roles, `RequireMultiFactorForPrivileged` (now
>   `RequireSignInLevel`) and `is_panel_operator` as an entry check.

Read first for PF-M3:
- `spec.md`: FR-801…FR-834 and SC-801…SC-813, with the operator's decisions of 2026-12-16.
- `research.md` (F18–F27, D-PF-41…D-PF-60), `data-model.md` (revision `0015`), `contracts/tenancy.md` (T, M, P, S,
  C, U, G, O, N, L) and `quickstart.md`.

PF-M3 in one line: **a member reaches only their own organisation's pages, in a role whose permissions the owner
controls; every later table and actor is tenant-aware by rule.** *(PF-M3.1 moved the pages from `/inbox` into `/admin` and
replaced the MFA rule below by a sign-in minimum per organisation.)*
- The operator's decisions (2026-12-16):
  - the §7.2 matrix is confirmed, and MFA is optional for agents (G6);
  - the operator's account owns tenant 1, named by `app:tenant-owner` after the deploy;
  - owners and admins adjust role permissions per tenant. Only the owner changes the admin role, and agents can
    never hold the governance capabilities.
- Revision `0015`:
  - contains REVOKEs only: no GRANT and no definer function, so `purge_content` stays the only definer (F26);
  - `create_tenant()` refuses a real tenant until row-level security exists (PF-M5);
  - `tenant_member_capabilities` is the one definition of "may do".
- MFA was Filament's built-in app method (F19). PF-M3.1 replaced `RequireMultiFactorForPrivileged` by `SignInSecurity`
  and `RequireSignInLevel`. The `UserFactory` now makes an ordinary account (N6).

Previous active feature: **PF-M6b — Automated retention (the retention engine)** (`specs/015-pf-m6b-retention-engine/`),
branch `pf-m6b/retention-engine` (created by the operator). Step 2 of the platform order.

> **Status (2026-12-16): live in production; closed.** T701–T741 are all done.
> - Deployed 2026-12-15 as `ab9df3b` (PR #25). `0013 → 0014` ran after the dump, once T739 had created
>   `ai_retention`.
> - The first midnight run (T741), evidence in `research.md` §3:
>   - `retention_daily` ran at 00:00 UTC and counted only;
>   - 0 purges, 0 purge markers, 0 stale alert excerpts.
> - Quickstart §3.3 was amended 2026-12-16 to compare row by row, because production keeps changing overnight.
> - Nothing is approved, so nothing purges. The payload class waits for PF-M6-E10 and the operator's approval
>   (quickstart §4).
> - Migration tests' drop-to-empty helpers must call `tests/support/schema.py::drop_retention_objects`. A later
>   revision's objects that no CASCADE reaches go there too.
> - Clarified 2026-12-13 (FR-716): `0014` narrows `telegram_updates` UPDATE for both runtime roles to every column
>   except `payload` and `payload_purged_at`.
> - Planning found that the panel reads administrator status from `chat_member` and `my_chat_member` payloads
>   (`ModeratorForm.php:151-166`), so those are `only_copy` and never purged (D-PF-28).

Read first for PF-M6b:
- `specs/015-pf-m6b-retention-engine/spec.md`: FR-701…FR-728 and SC-701…SC-711.
- `plan.md` and `research.md` (F1–F17, D-PF-22…D-PF-40).
- `data-model.md` (revision `0014`), `contracts/retention.md` (R, P, D, J, O, A, N, L) and
  `contracts/scheduler-amendment.md`.

PF-M6b in one line: **one audited path can remove a value, and only for a class whose exact scope the operator
approved and whose first dry run they confirmed. In PF-M6b nothing is approved.**
- `retention_classes` has a database-generated scope hash. An approval and a confirmation hold only for the hash
  they were given (MTD-20).
- `purge_content()` is `SECURITY DEFINER`, owned by the NOLOGIN `ai_retention` (created once per cluster by the
  superuser: `make retention-role`, or `scripts/prod/retention-role.sh`). EXECUTE belongs to `ai_app` alone. It
  nulls only registered columns, on rows whose verdict is `due`, and writes one `purge_events` row per call, which
  holds no values.
- The Telegram classes:
  - text (`telegram_message_text`) and non-moderator names (`telegram_member_names`) are archive classes that
    count and remove nothing (option C);
  - payloads (`telegram_update_payloads`) are a purge class, off until PF-M6-E10 and the operator's approval.
- `retention_daily` is the scheduler's first job. It runs just after 00:00 UTC, because claims are now keyed to
  aligned windows (amends 014's C3 and SC-601).
- Approval runs only through operator commands with the migrator's credentials. The runtime roles can only read
  the registry.

Previous active feature: **PF-M1a — Runtime reliability, part a** (`specs/014-pf-m1a-runtime-reliability/`), branch
`pf-m1a/runtime-reliability` (created by the operator). It is the first milestone of the intelligence platform.
The plans are in `docs/plan/{platform,communication,knowledge,intelligence}/`, and how to run them is in
`docs/runbooks/intelligence-platform-runbook.md`.

> **Status (2026-12-15): live in production** (PR #24, `d6667b4`, deployed 2026-12-15; `/health` `ok`, the
> scheduler alive).
> - T601–T645 and T647 are done. `make check` was green, and the development smoke is recorded in `research.md` §3.
> - T646 (A5's alerting) waits for PF-M0-E2.

Read first for PF-M1a:
- `specs/014-pf-m1a-runtime-reliability/spec.md`: FR-601…FR-631 and SC-601…SC-609.
- `plan.md` (the Constitution Check and the implementation order) and `research.md` (D-PF-01…D-PF-21).
- `contracts/scheduler.md` (S, L, C, G, V, N) and `contracts/health.md` (the new `/health` components).

PF-M1a in one line: **periodic work no longer depends on the Telegram poller, and a stopped component shows in
`/health`.**
- `ai-scheduler`:
  - Redis only and enqueue only;
  - a holder lease (`ai:scheduler:lease`) plus per-job interval claims, so a job runs at most once per interval;
  - a heartbeat;
  - an empty registry; PF-M6b adds the first job.
- **The moderation tick stays in the poller until PF-M1b.**
- `/health`:
  - `scheduler` is required, so a dead scheduler, or a job late by its interval plus 10 minutes, gives 503;
  - `queues` and `gateway_state` are optional;
  - `telegram_ingestion` gains `oldest_pending_update_age_s`.
- Hygiene:
  - `/docs` is off unless `API_DOCS_ENABLED`;
  - the `GATEWAY_*` settings are wired, and a test fails on any unread setting;
  - `tenant_id` joins the log whitelist;
  - a PHP test-database guard at PHPUnit bootstrap;
  - no `artisan migrate` and no `n8n`.
- No schema change; CI is deferred (G22).

Previous active feature: **TG-M6 — Alerts** (`specs/013-tg-m6-alerts/`), closed 2026-12-12. The branch was
`m6/alerts`, created by the operator.

> **Status (2026-12-12): live in production; closed.** Tasks T501–T553 are done. Deployed 2026-11-23
> (`1858a03`, revision `0013`); the first rule (`incident_flagged`) has been on since 2026-11-24, with 60 alerts
> sent by 2026-12-12 (T553). Rule guide: `docs/runbooks/tg-alert-rules.md`.
> - **The panel:** Alert Rules (no delete), Alerts (read-only, paged at 10), "Use as alert destination" and
>   "Stop using" on Telegram Groups, and an "Alerts" section on the incident page.
> - **`make tg-doctor`:** reports the destination (D5).
> - **Rollback:** reading the panel at `79e7898` needs no downgrade first (`quickstart.md` §5).

Read first for TG-M6:
- `specs/013-tg-m6-alerts/spec.md`: FR-501…FR-580 and SC-501…SC-510. Clarified 2026-11-12:
  - quiet hours per rule, suppressed and never sent;
  - a redacted 100-character excerpt;
  - Arabic only.
- `specs/013-tg-m6-alerts/contracts/alerting.md`: **the** contract.
  - Sections: destination (D1–D5), rules (R1–R8), firing (F1–F8), delivery (V1–V7), presses (B1–B8),
    updates (U1–U6), panel (S1–S7), figures (M1–M3), never (N1–N10), limitations (L1–L7).
- `specs/013-tg-m6-alerts/contracts/alert-messages.md`: every Arabic string the bot sends.
- `specs/013-tg-m6-alerts/research.md` (Findings 24–34, D-TG-211…228) and `data-model.md` (revision `0013`).

TG-M6 in one line: **the system speaks in one place, the alert group, once per rule, subject and repeat; a
button press there is an act like a panel act.**
- **The destination:** one chat, `telegram_chats.is_alert_destination`. The database refuses a monitored
  destination, in both directions.
- **Firing:** rules are operator data, with no threshold in code. The tick enqueues `evaluate_alert_rules`
  (five triggers, set-based over the views, `uq_alerts_dedupe`). `deliver_alert` posts at most once and never
  retries an unknown outcome.
- **Buttons:**
  - the act kinds are `alert_handled` (a confirmation), `alert_false_positive` and `alert_take`, each in
    `moderation_actions` with `alert_id` and the callback's update;
  - the state view's false-positive lateral reads both closure kinds;
  - `attention_item_assignee` gains a take branch.
- **Edits:** driven by the tick from the derived state, never by the panel, which cannot call Telegram.
- **Silence:** `send_message`, `edit_message_text` and `answer_callback_query` are called only from
  `alert_delivery.py`, behind a runtime guard. There is still no ban, restrict, delete, react or pin method.

Previous active feature: **TG-M2.1 — Group Teams and First-Action Assignment** (`specs/012-tg-m2-1-group-teams/`,
branch `m2.1/group-teams-first-action`). It amends TG-M2's ownership contract and TG-M3/TG-M4's
attribution; everything below still holds except where 012 amends it (each amended clause carries a dated
"Amended by TG-M2.1" note).

> **Status (2026-10-19): implemented, awaiting the operator.** Tasks T401–T415 are done; T416 (development
> smoke) and T417 (deploy, add the production group's second moderator, link panel accounts) are the
> operator's (`quickstart.md`).

> **TG-M4.1 (2026-10-21, same branch): 👀 resolves an incident.** Plan of record:
> `docs/plan/telegram/tg-eyes-reaction-resolution-plan.md` (E1–E10).
> - An **active** moderator's 👀 on the flagged message is recorded as a `reaction` with `confirmation`
>   strength (revision `0012`, `ck_actions_reaction_confirmation`), decided once at write time by
>   `domain.incident.reaction_strength`. Any other reaction still acknowledges.
> - A confirming reaction takes the incidents lock (H4). Removing or changing 👀 never reverses a
>   resolution. On a question, 👀 still only takes it.
> - The panel reads "Reaction 👀 — handled" and shows **Resolved by**.
> - The Assigned column says "Not taken by the team" once a row has ended untaken.
> - `make tg-doctor` flags a monitored chat whose reactions exclude 👀.
> - TG-M6 will send alerts to one shared private moderators' group (master plan, TG-M6 note). Not built.

Read first for TG-M2.1:

- `docs/plan/telegram/tg-group-teams-first-action-plan.md`: the plan of record (D1–D4, R1–R7), approved
  2026-10-19.
- `specs/012-tg-m2-1-group-teams/contracts/group-teams.md`: **the** contract — teams (T1–T7), acts and
  assignment (G1–G7), crediting panel acts (C1–C2), figures (F1–F5), screens (S1–S5), never (N1–N6).
- `specs/012-tg-m2-1-group-teams/data-model.md`: revision `0011` — the index swap, `closed_by_moderator_id`,
  three views.
- `specs/012-tg-m2-1-group-teams/research.md`: Findings 20–23, D-TG-201…210.

TG-M2.1 in one line: **a group has a team; an item or incident belongs to the first team member who acts
on it.**
- A team is several current `primary` rows (`uq_assignment_one_current_membership`, one per moderator per
  group). `team_at(chat, t)` — the view `moderation_team_intervals`, following a migration one hop — is the
  one definition; `responsible_at` is gone.
- Nothing is assigned at open. `attention_item_assignee` / `moderation_incident_assignee` derive the
  assigned moderator from recorded acts (reply, dismissal, reaction; any non-reversal evidence) by a team
  member at that instant, at or before the end. **Never stored, never updated.**
- `responsible_moderator_id` is frozen: new rows NULL, no figure reads it.
- A panel act by a linked account (`moderators.user_id`) records the moderator at write time
  (`closed_by_moderator_id`, `actor_moderator_id`) — amends TG-M4 H7.
- Figures: "My groups" is every old per-moderator statement with its predicate swapped for "on the team at
  `opened_at` / `detected_at`" (a one-member team gives the old number; a miss counts for every member);
  "My work" is what they took and answered. Python and PHP quote the same SQL.
- Panel: Assigned column, Mine filter (default for a linked account; not access control), Groups › Team,
  Add to group / End / Replace with…, deactivation ends memberships.

Previous active feature: **TG-M5.3 — A Separate Attention Judgement** (`specs/011-tg-m5-3-attention-judgement/`). It
builds on TG-M5.2 (stopped, history), TG-M5.1 (`specs/009-tg-m5-1-ai-attention/`) and TG-M5
(`specs/008-tg-m5-ai-classification/`). Those are below and still hold, except where 011 or 012 amends them.

> **Status (2026-10-09): closed.** Every task is done or recorded (`tasks.md`, T001–T095; Phase 10 included).
> - **Shipped and deployable: Story 1.** The "Member discussion" dismissal, per-reason breakdowns, "dismissed (any
>   reason)".
> - **Complete and switched off: the attention judgement.**
>   - Revision `0008`, the `attention` role, the setting.
>   - Shadow dispatch (`judge_attention` on `moderation_attention`, before `classify_message`).
>   - `open_item` opening from the judgement, with the SPAM_OR_AD/ABUSE veto. The opener needs both
>     `MODERATION_AI_ATTENTION_FROM` and `MODERATION_ATTENTION_PROMPT_VERSION` (D-TG-199), and `classify_one` no
>     longer re-flags.
>   - Qualification version 2 (`make qualify TASK=…`; `qualify-moderation` an alias).
>   - The C9′ and C10a–c figures.
> - **`attention_v1`** (`a55308ca…`, e4b) was frozen and `QUALIFIED` under Policy D (2026-10-07/08; T077 read a
>   37-line fresh sample).
> - **Policy D′** (2026-10-09, option (a): outside institutions are not the team's) superseded Policy D.
>   - Its second cycle (`docs/plan/telegram/tg-m5-3-attention-v2-addendum.md`, Phase 9b) **stopped under W-7′:**
>     no V2 candidate passed, nor V2-AR after the one revision. So there is no `attention_v2`, and `attention_v1`
>     is frozen history, unqualified under D′.
>   - The second cycle's sets: `real-attention-fresh-v1.jsonl` (tuning), `attention_validation_scope_fixtures.jsonl`
>     and `attention_heldout_v1_fixtures.jsonl` (validation, byte-identical, SHA-pinned). A3 is judged per
>     validation set.
> - **Today:** AI-assisted opening is off and the rules alone open question items. Both attention settings are
>   blank in development, and the services were recreated.
> - **Rebuild the `migrate` tool image** before `make migrate` or `make qualify` when it may be stale.
> - **Next is an operator decision:**
>   - measure rule-opened noise via "Member discussion" dismissals, which may point to a rule-set milestone;
>   - or open a third attention round (e.g. D7's "unclear whose" clause).

Read first for TG-M5.3:

- `docs/plan/telegram/tg-m5-3-attention-judgement-plan.md`: the plan of record (§16 items 1–19 approved), §3a
  bursts, §5a Policy D.
- `docs/plan/telegram/tg-m5-3-attention-v2-addendum.md` (approved 2026-10-09): Policy D′ (D0, outside institutions
  are not the team's), `attention_v2`'s second cycle, the sets and fixed topics.
- `specs/011-tg-m5-3-attention-judgement/spec.md`: FR-301…FR-341, SC-301…SC-310, clarifications 2026-10-06/07.
- `specs/011-tg-m5-3-attention-judgement/plan.md`: implementation order (Story 1 first, alone), Constitution
  Check, file list.
- `specs/011-tg-m5-3-attention-judgement/contracts/`:
  - `dismissal-reasons.md` (K1–K12);
  - `attention-judgement.md` (J, AE1–AE2, P, S, Policy D, A1/A2/V, W, F, N, limitations);
  - `attention-metrics.md` (C9′, C10a–c);
  - `qualification.md` v2 (A1–A9, Q5–Q12, reported lines, W-1…W-7).
- `specs/011-tg-m5-3-attention-judgement/research.md`: Findings 14–19 and D-TG-182…199.
- `specs/011-tg-m5-3-attention-judgement/data-model.md`: revision `0008`, the `close_reason` vocabulary, fixture
  keys.

TG-M5.3 in one line: **the question "does this need the team?" gets its own instruction, record, model role and
qualification.**
- **Story 1, first and alone:** a "Member discussion" dismissal, per-reason breakdowns beside unchanged
  dismissal counts, and "dismissed (any reason)" wording.
- **The judgement:**
  - `attention_v1` answers one of six intents (`asking`, `discussion`, `informing`, `social`, `offering`,
    `other`);
  - `needs_response = (intent == "asking")` is the only derivation;
  - it is dispatched at ingest, independent of moderation, and skipped when the message's own words open the
    rules (AE2).
- **Opening:** `open_item` reads the judgement after the rules decline. A SPAM_OR_AD or ABUSE classification
  vetoes it. The classification-sourced opener is removed, and opening needs both
  `MODERATION_AI_ATTENTION_FROM` and `MODERATION_ATTENTION_PROMPT_VERSION`.
- **Scheduling is deployment policy, not contract:** today Attention goes first on the shared `ai-classifier`
  worker, by actor priority.
- `classify_v2`, routing, incidents and TG-M3's rule set and bursts are unchanged. There is no burst-level model
  input; L-B1 is documented and measured.

> **TG-M5.2 status (2026-10-06): stopped under FR-216.** `classify_v3` never froze, and the allowlist is
> `classify_v1` and `classify_v2`. Kept: `make qualify-moderation`, the fixture keys and the gate. Development
> runs e2b + `classify_v2`; the e4b profile stays registered (inactive) and installed.

Read first for TG-M5.2 (history):

- `docs/plan/telegram/tg-m5-classify-v3-plan.md`:
  - §1–§4: root cause. needs_response followed the *topic*, not the *function*;
  - §14: three e2b tuning rounds hit the stop condition;
  - §16: e4b measurement.
- `specs/010-tg-m5-2-classify-v3/spec.md`: FR-201…FR-216, SC-201…SC-208, clarifications (2026-10-04):
  - Policy S;
  - one call, not Option B;
  - the model is qualified on the production host;
  - tracked exceptions (Option A).
- `specs/010-tg-m5-2-classify-v3/plan.md`: implementation order and Constitution Check.
- `specs/010-tg-m5-2-classify-v3/contracts/classify-v3.md`: V1–V7, starting draft F1, freeze protocol (≤ 2
  rounds), X1–X5.
- `specs/010-tg-m5-2-classify-v3/contracts/qualification.md`: `make qualify-moderation`, scoring S1–S6, gate
  Q1–Q12, verdicts, R1–R3, N1–N4.
- `specs/010-tg-m5-2-classify-v3/research.md`: Findings 10–13 and D-TG-172…181.

TG-M5.2 in one line: **freeze one instruction, qualify the model.**
- `classify_v3` (opt-in) separates *asking* from *informing*, under Policy S: a bare course statement is a check.
- v2's advert and abuse wording stays byte-identical, and so does "Always false for SPAM_OR_AD, ABUSE and
  CHITCHAT.".
- A read-only command judges one profile-and-instruction pair over every benchmark set. Ambiguous and tracked
  lines are kept out of the hard gates, and the command prints QUALIFIED, NOT QUALIFIED or INCOMPLETE.
- Production enables AI Attention only on a QUALIFIED pair.
- No migration, no schema change, no TG-M5.1 change, no rule change, no PHP change.
- Development stays on e2b with `classify_v2`.

Read first for TG-M5.1:

- `docs/plan/telegram/tg-m5-1-ai-attention-plan.md` — the approved 15-point analysis (2026-10-03)
- `specs/009-tg-m5-1-ai-attention/spec.md` — FR-101…FR-112, SC-101…SC-105, four clarifications (2026-10-03)
- `specs/009-tg-m5-1-ai-attention/contracts/attention-opening.md` — **the** TG-M5.1 contract: the gate (G1–G6),
  opening (O1–O5), reconciliation (I1–I4), live vs catch-up (L1–L3), time (T1–T4), dual-purpose (D1–D2), the
  benchmark (B1–B4), never (N1–N6), limitations (§9)
- `specs/009-tg-m5-1-ai-attention/quickstart.md` — benchmark, switch on (`MODERATION_AI_ATTENTION_FROM`), live
  check, rollback

TG-M5.1 in one line: **the rule set has the first word; a live prediction may add a second.** When rule set v1
declines a burst, TG-M3's own `open_item` may open `source='ai'` from a live prediction passing the pure gate
(`proposes_attention` + `within_attention_window`), on TG-M3's anchor, clock and owner. A late prediction
re-flags its message through E5's mechanism (`request_rejudgement`, under `chat_lock`); the sweep converges.
Blank switch = TG-M5 exactly. No migration.


Read before working on this feature:

- `specs/008-tg-m5-ai-classification/plan.md` — implementation plan, Constitution Check, the four operator items (**all approved 2026-09-27**)
- `specs/008-tg-m5-ai-classification/spec.md` — requirements (FR-001…FR-070), success criteria, clarifications (2026-09-27 ×2, 2026-10-01 ×3)
- `specs/008-tg-m5-ai-classification/research.md` — 35 decisions (D-TG-129…D-TG-163), 11 probes, **8 findings** (7–8 in the §6 amendment, 2026-10-01)
- `specs/008-tg-m5-ai-classification/data-model.md` — revision `0007`: two tables, the incident links, the `moderation` role
- `specs/008-tg-m5-ai-classification/contracts/classification-pipeline.md` — **the** TG-M5 contract: enqueue (Q1–Q4), the instructions `classify_v1` (§2) and `classify_v2` (§2a, opt-in), byte for byte, eligibility (E1–E10), input (P1–P5), the call (O1–O6), routing (R1–R13), opening (A1–A6), failure (F1–F6), idempotency (I1–I4), commands (C1–C5), what may never happen (N1–N10)
- `specs/008-tg-m5-ai-classification/contracts/classification-metrics.md` — the exact SQL behind every classification figure (C1–C8, M1–M22)
- `specs/008-tg-m5-ai-classification/contracts/control-panel-classification.md` — the model's view, Possible Violations, Classification Accuracy, the words
- `specs/008-tg-m5-ai-classification/quickstart.md` — smoke first, switch on, the live check, reading the figures, 16 known limitations

This is the sixth milestone of a **second bounded domain**. Its source plan of record is
`docs/plan/telegram/telegram-moderation-intelligence.md` (TG-M0…TG-M10); the operator's human steps are
`docs/runbooks/tg-operator-prerequisites.md` — **§C's TG-M5 row (Ollama running; 5–10 real Arabic messages
with known labels, kept outside the repo) is the smoke-test prerequisite**. Every automated test runs with the
model scripted and no runtime, credential or network.

TG-M5 puts **the first model** in front of the domain: each eligible message gets one immutable prediction
(category, needs-response, needs-moderation, severity, self-reported confidence). A confident, coherent violation
opens a TG-M4 incident (`source='ai'`); an uncertain or self-contradicting one is listed on **Possible
Violations**; below the floor it waits for TG-M8. **The model opens no question and closes nothing** (TG-M5; since TG-M5.1 a live prediction may open a question the rules declined, through `open_item`, while `MODERATION_AI_ATTENTION_FROM` is set — it still closes nothing). Still no
alert, no outbound message, no bot action. Alembic revision `0007` is consumed; `0008`–`0013` have since been taken (TG-M5.3, the panel account,
the link rule, TG-M2.1, TG-M4.1, TG-M6).

The rules that carry this milestone:

- **A prediction is a claim.** Recorded once, with model, `prompt_version`, `taxonomy_version`, `model_run_id`,
  route and the thresholds in force — **never updated, never deleted** (`message_classifications`, no text).
- **The model sees words, never people.** The first-posted text is re-extracted from the message's own captured
  event, normalised, **redacted before the gateway**; the request is `system` = the configured instruction
  (`MODERATION_PROMPT_VERSION`: `classify_v1` default, `classify_v2` opt-in) + `user` = redacted text, nothing
  else. Never log text or the model's raw output.
- **One definition each.** Eligibility (E1–E8) and routing (R1–R6) are pure functions in
  `app/domain/moderation/classification.py`; the panel reads their stored outputs and never recomputes them.
- **The model never touches the lifecycle.** A prediction is not evidence; a model-opened incident goes through
  TG-M4's own `insert_incident`, in the same transaction as its prediction, and then lives exactly like any other.
- **Two conservative readings, approved** (operator item 4): consistency is judged both ways (an advert with
  needs-moderation false is *inconsistent* and listed); the group's linked channel's automatic forwards are excluded.
- **Catch-up is measurement only.** `classify_chat` and anything re-derived never open an incident or list anything.
- TG-M4's rules all still hold: seeing is not acting; nothing is called a deletion; incident state is derived from
  the views; human acts are guarded inserts under `pg_advisory_xact_lock(hashtext('moderation:incidents'))`;
  `moderation_actions` is append-only.

Eight measured facts that drive this design (see research.md §0 and §6):

1. ⚠ **The model reasons before answering** — at the plan's 128 tokens every answer was cut off.
   `reasoning_effort: "none"` (profile param, forwarded by the provider) → complete, ~1 s, deterministic. Operator item 1, **approved**.
2. ⚠ **Confidence barely moves** — 0.90–1.00 on everything. The band will be nearly empty; the model's
   false-positive count (C3) is the real control. Operator item 3, **decided**: keep 0.60 / 0.85, never treat
   confidence as a safety signal; the **pilot false-positive rate of model-opened incidents is the operational gate**.
3. ⚠ **Moderation cannot import `app.providers.llm`** — the gateway package exports the request types. Operator item 1, **approved**.
4. ⚠ **A classification waiting for the lane holds a worker thread** — own queue `moderation_classify`, own
   one-thread `ai-classifier` service, `ai-worker --queues default`. Operator item 2, **approved**.
5. ⚠ **An edit overwrites the stored words** — the model reads the captured event, not `telegram_messages`.
6. ⚠ **The gateway retries cut-off answers and returns no call id** — classifier gateway `max_retries=0`,
   task-level transient retry; responses carry `model_run_id`. Operator item 1, **approved**.
7. ⚠ **`classify_v1` decides "advert" on surface cues** — greeting- or emoji-wrapped adverts and private-contact
   service offers came back needing no moderation at 0.90–1.00 (real benchmark 9/12). **Decided 2026-10-01**:
   opt-in `classify_v2` (D-TG-162/163; 12/12 needs-moderation on the real set); thresholds unchanged; the
   students-may-not-post-links rule is deterministic and deferred to its own milestone, never put in a prompt.
8. ⚠ **The runtime ignores the profile's `num_ctx`** — Ollama runs at `OLLAMA_CONTEXT_LENGTH` (8192); keep it ≥
   4096 (a long emoji-heavy advert is ~2,200 tokens under `classify_v2`). Not fixed here: M1/runtime territory.

Architecture rules, mechanically enforced by `make check`:

- **no `httpx` / `ollama` / `openai` import outside `app/providers/`** (M1); moderation reaches a model **only**
  through `app.application.gateway`;
- **moderation modules may import only** `app.{domain,application}.moderation`, `app.providers.telegram`,
  `app.workers.tasks.moderation`, `app.application.gateway`, `app.infrastructure`, `app.domain.model_profile`;
- **no assessment-side module may import moderation** (composition roots — `app/main.py`, `app/workers/`,
  `app/scripts/`, and `app/`-root files such as `app/telegram_main.py` — are exempt **by directory**);
- **no Telegram SDK** outside `app/providers/telegram/`, and the provider exposes **no** ban / restrict /
  delete / react method;
- **no message text in any log line** (check 4). Correlation keys: `incident_id`, `message_id`,
  `update_id`, `chat_id` — never `message` (TG-M0's D-TG-24);
- **`app/domain/moderation/{attention,incident,classification}.py` stay pure**: no I/O, no clock, no session;
- **every `classify_vN.md` is pinned by its SHA-256** — a new wording is a new file, a new version and a new
  `ModerationPromptVersion` entry; the allowlist, the files and the pins are one set (tested).

Panel rules: Alembic owns the schema — **no migration from Filament**; no platform call, **no model call**,
no bulk action, **no average and no composite score anywhere** (tested); **no state, route or eligibility
computed in PHP**. Confidence is always "self-reported", never a percentage or a probability. Feature tests use
`DatabaseTransactions` against `injaz_ai_test` — never `RefreshDatabase`, `DatabaseMigrations` or
`migrate:fresh`. No `GRANT` in a migration: the migrator's default ACL reaches `ai_control` and `ai_app` for new
tables and views. Arabic content keeps `dir="auto"` **per field**. **The panel is bilingual** (2026-10-13,
`docs/plan/telegram/tg-panel-bilingual-plan.md`, superseding D-TG-56's "English and LTR"): English is the default
and the key; Arabic (RTL) is chosen per browser from the user menu (`panel_locale` cookie, `SetPanelLocale`,
persistent). Every new UI string goes through `__()` with an entry in `lang/ar.json` and the English left
byte-identical. `PanelTranslationCoverageTest` fails otherwise. The Arabic keeps the English promises: no deletion
word on incident screens (`IncidentWordingArabicTest`), and confidence "يقدّرها النموذج بنفسه", never a
probability.

**Amended by PF-M6b (2026-12-13)**. The only exceptions to “No `GRANT` in a migration” are the grants
allowed by `docs/plan/platform/multi-tenant-architecture.md` §5 rule 3. Revision `0014` is the first to
apply the rule with explicit `REVOKE` and `GRANT` statements.

Previous milestones (still current infrastructure): `specs/001-m0-foundation/`,
`specs/002-m1-model-gateway/`, `specs/003-tg-m0-moderation-foundation/`,
`specs/004-tg-m1-telegram-ingestion/`, `specs/005-tg-m2-groups-and-ownership/`,
`specs/006-tg-m3-response-tracking/`, `specs/007-tg-m4-policy-incidents/`. The M1 gateway gains four additive
extensions (operator item 1) and nothing else. Consumed here: M1's gateway, lane, breaker, accounting and fake
provider; TG-M0's normaliser and redactor; TG-M2's `derive_message` and `rederive_chat.py`; TG-M3's stoplist,
accuracy figures and Live Attention Queue (one column added); TG-M4's incidents, views, `openOn`, figures table
and incident pages.

Project-wide, always: `.specify/memory/constitution.md`. Its non-negotiables in one line —
`injazedu/` is read-only, Git actions belong to the operator, and no test may touch a database
whose name lacks `_test`.

**Which tests we write** (constitution I, decided by the operator on 2027-01-01, for every spec, plan and task):
- Only for: security, privacy, permissions and the separation of organisations; message integrity; data integrity; external API contracts; a real bug; critical business logic and core workflows. A test task names its reason.
- Not for every requirement or contract clause, wording, trivial UI or framework behaviour, and not for what another test already proves. Faults are planted for serious risks only.
- More than about 30 seconds more in `make check` for one milestone: review its tests. It is no hard limit.
- While working, run only the area that changes; run `make check` once at the end of a group.
- No existing test is deleted without the operator's yes. The speed of the suite is side work: `docs/plan/side/test-issue.md` (P1, P4, P6 and D2 are done; D3 waits for the operator).

Broader context: `docs/plan/core/final-injazedu-local-ai-code-agent-implementation-plan.md`.
<!-- SPECKIT END -->
