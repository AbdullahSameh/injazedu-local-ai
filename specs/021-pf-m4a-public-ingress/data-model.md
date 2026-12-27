# Data Model: PF-M4a — revision `0020`

**Spec**: [spec.md](spec.md) · **Decisions**: [research.md](research.md) D-PF-96…D-PF-115

`0020_ingress_role.py`, `down_revision = "0019"`. One GRANT. No table, column, function, trigger, view, feature, permission or retention
class.

## 1. The login and its right

| | |
|---|---|
| Role | `ai_ingress`: LOGIN; not superuser, no CREATEDB, CREATEROLE, REPLICATION or BYPASSRLS; a member of no role |
| Schema `public` | USAGE |
| `inbound_events` | INSERT on the columns `provider`, `body_sha256`, `body`, `signature_ok` |
| Settings of the role | `log_error_verbosity = terse`, `log_parameter_max_length = 0`, `log_parameter_max_length_on_error = 0` (ingress D5) |
| Everything else | nothing |

- The other columns get their defaults: `received_at` is the database's clock and `state` is `pending`, so the service can set neither.
- `id` is an identity column. Inserting needs no right on its sequence (F75).
- The default privileges of `01-roles.sql` name `ai_app` and `ai_control` only, so a later table gives `ai_ingress` nothing.

**The role belongs to the cluster, so it is not made by the revision.** As `ai_retention` in PF-M6b:

| Where | How |
|---|---|
| Development | `make ingress-role`: both databases |
| Production | `scripts/prod/ingress-role.sh`, once, before the deploy; on a new server, after Postgres first runs |

Both run `scripts/ingress_role.sh`. It adds a random `AI_INGRESS_PASSWORD`, `INGRESS_DATABASE_URL` and `INGRESS_HOST_PORT` to `.env` if they are
missing, creates the secret folders, and runs `infra/postgres/ingress-role.sql` as the superuser **on the running database**. It prints no
value, and running it again changes nothing but sets the same password again.

**Postgres is not restarted** (EC-6, D-PF-106). Its container gets no new setting, so Docker leaves it alone, and `CREATE ROLE` works at once.
The initdb files do not change either: a cluster without the login is refused by the revision, with a message that names the script.

## 2. The revision

- **Up:** it first checks the role as the table above says, and stops with a message that names the two commands if anything is
  different. Then the one GRANT.
- **Down:** the matching REVOKE. It never refuses: stored deliveries stay, and `ai_app` reads them as before.
- This is a new right for a login in a migration. It is listed in multi-tenant §5 rule 3 as a dated exception.

## 3. Settings

| Name | Where | Value |
|---|---|---|
| `AI_INGRESS_PASSWORD` | `.env` | random; read by the script and by the tests, by no container |
| `INGRESS_DATABASE_URL` | `.env` | passed to `ai-ingress` as its `DATABASE_URL` |
| `INGRESS_HOST_PORT` | `.env` | `18090` |
| `INGRESS_SECRETS_DIR` | not set | the folder of S1. Only the drill sets it, for its own run |

None of them joins the application's `Settings`. `.env.example` and `.env.production.example` list the first three.

## 4. Files

The volume `media-data` (contracts/media-store.md K2). `message_attachments` already has `storage_key`, `sha256`, `mime_type`, `size_bytes`
and `download_state`. No row and no file exists before CM-M2, which registers the class with the retention engine (R-11).
