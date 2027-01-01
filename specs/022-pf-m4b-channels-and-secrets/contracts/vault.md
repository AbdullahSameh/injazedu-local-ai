# Contract: the vault (PF-M4b)

**Spec**: [../spec.md](../spec.md) · **Data**: [../data-model.md](../data-model.md) §3 · **Who uses it**: [webhook-addresses.md](webhook-addresses.md),
[channels-panel.md](channels-panel.md)

The labels (K, S, O, C, E, R, B, N, L) are local to this contract.

## K — Keys

- **K1** One pair per reader: `ingress` (the public webhook service) and `worker`. X25519, as libsodium makes them.
- **K2** The private half is a file, `<folder of the reader>/<name>.key`: 64 hex digits, mode 600. The name is the first 16 hex digits of the SHA-256 of the
  public half. The folder is mounted read-only at `/run/secrets/vault`, in that one service.
- **K3** The public half is a row of `vault_keys`. One per reader is current; the others are retired.
- **K4** `scripts/vault_keys.sh`, through `make vault-keys` in development and `scripts/prod/vault-keys.sh` on the server. It runs
  `app/scripts/vault_keys.py` in the `migrate` container, with the migrator's login and both folders:

  | Command | Does |
  |---|---|
  | `prepare` | creates the folders, mode 700. Needs neither the image nor `0021`, so it runs before the deploy |
  | `create` | makes a pair for each reader that has none. Running it again changes nothing |
  | `rotate <reader>` | R |
  | `new <reader>` | after a lost key: a new pair, without the old one. The sealed values of the old key are deleted, and the panel says "Cannot be opened" for each secret (EC-12) |
  | `status` | per reader: the current name, whether its file is there and fits, how many values are sealed for it, how many its service can open |
- **K5** It prints names, dates and counts, never a private half. `create`, `rotate` and `new` write one audit event of the platform.
- **K6** It refuses on a key folder that others can read, and for a database whose revision is older than `0021`.

## S — Sealing (the panel)

- **S1** `App\Support\Vault` is the only place that seals: `sodium_crypto_box_seal` with the current public half of each reader that the kind needs:

  | Kind | Sealed for |
  |---|---|
  | `app_secret` | `ingress` and `worker` |
  | `verify_token` | `ingress` |
  | `access_token` | `worker` |
  *Amended by CM-M2 (2026-12-30), 023 `contracts/asking-meta.md` R2, T3: of the panel's side that stays true, also for the PIN of a number. The worker
  seals too, in `app/infrastructure/vault.py`: only an access token that Meta has renewed, only in the place of the former one.*

- **S2** In one transaction: the row of `vault_secrets`, its sealed values, the audit event. Without a current key for one of the readers it throws
  `VaultHasNoKey` before anything is written (FR-1416).
- **S3** If the database answers `vault_key_retired`, the key was rotated in that moment. It reads the keys again and seals once more. A second
  refusal is an error.
- **S4** Before sealing, white space around the value is removed. White space inside, an empty value and more than 4,096 characters are refused.
- **S5** The fingerprint is the first 8 hex digits of the value's SHA-256.
- **S6** Every method that takes a value marks it `#[SensitiveParameter]`, and the value is wiped from memory after sealing (`sodium_memzero`).

- **S8** `SecretService::set()` covers both the first value and a replacement; what stands there decides which event is written.
- **S7** The verify token is made here: 48 hex digits from `random_bytes(24)` (EC-8).

## O — Opening (Python)

- **O1** `app/infrastructure/vault.py` is the only module that opens. It loads PyNaCl and nothing else of ours.

  ```python
  class KeyRing:
      def __init__(self, folder: Path) -> None: ...
      def open(self, key_name: str, sealed: bytes) -> bytes: ...   # raises CannotOpen
  ```
- **O2** The folder is read when a key name is not known yet, so a new key needs no restart. A key whose public half does not fit its file name is not used.
- **O3** `CannotOpen` holds no value, no key and no text of the library. It is one error for a missing key, a wrong key and a damaged value.
- **O4** Only `ingress_main.py`, `app/workers/tasks/`, `app/scripts/`, and the messaging modules `addresses.py`, `credentials.py` and `upkeep.py` may import it. `app/main.py`, the scheduler and the bot may not (check 6,
  B9). The classifier runs the same code as the worker; it has no key folder.
  *Amended by CM-M2 (2026-12-30): and `meta_questions.py`, which opens the token, the app secret and the PIN for one question.*
- **O5** The worker opens an access token for one message and keeps nothing (D-PF-150): `access_token_for(tenant_id, channel_account_id)` in
  `app/application/communication/credentials.py`. It reads `channel_readiness`: only an account that is confirmed and not suspended, a sending connection that is not ended, an
  app in use and a current token give one. It returns the `Secret` of CM-M1, or raises `NoCredential`. `sending.py` then rejects the reply with
  `no_secret`, as today. Before that it tries again after the pauses of CM-M1: nothing can have been sent, and the key may come back.
  *Amended by CM-M2 (2026-12-30), 023 `contracts/sending.md` O4: `credentials_for()` gives the token and the app secret, because every call carries a
  proof made of both. A reply without them still ends with `no_secret`.*

## C — Can its service open it?

- **C1** The worker's job `vault_upkeep` runs every 30 seconds, on the queue `default`. It opens each sealed value for `worker` whose secret is not
  over, and writes `vault_checks`. It writes no value anywhere, not even its length.
- **C2** The public service does the same for its own, and reports it at `/status` ([webhook-addresses.md](webhook-addresses.md) T). The recorder of
  `ai-api` writes it.
- **C3** What the panel shows, per secret, first match wins:

  | Condition | Word |
  |---|---|
  | one of its readers says no | **Cannot be opened** |
  | the public service does not look at it, because its app or address is off | **Not checked while it is off** |
  | one of its readers has not answered in the last 5 minutes | **Waiting for the service** |
  | otherwise | **In use** |

## E — Ending and erasing

- **E1 Replace, a normal change.** An app secret: a former one that is still valid ends (`replaced`); the current one gets `valid_until = now() + 7
  days`, by the database's clock; the new one becomes current. Verify and access tokens: the current one ends at once (`replaced`).
- **E2 Replace, it leaked.** The current and the former one end at once (`leaked`).
- **E3 Revoke.** The current and the former one end at once (`revoked`), and nothing takes their place.
- **E4 End the former one now.** It ends (`replaced`).
- **E5** `vault_upkeep` gives a former secret whose 7 days are over its end (`expired`), and deletes the sealed values of every secret that is over
  (FR-1419). So a value is gone about a minute after it is over.
- **E6** The row in `vault_secrets` stays: kind, owner, fingerprint, who, when, why.

## R — Rotation

- **R1** `rotate <reader>`:
  1. writes the file of the new key;
  2. in **one transaction**, with `LOCK TABLE vault_sealed IN SHARE ROW EXCLUSIVE MODE`: retires the old key, adds the new one, opens every sealed
     value of the old key, seals it for the new one, deletes the old row;
  3. waits until the reader reports that it opens all of them, for 3 minutes at most;
  4. removes the file of the old key.
- **R6** Step 3 counts only what the reader looks at: the public service sees no app or address that is off. And only reports from 30 seconds after
  the change count, because the service may use its list that long (webhook-addresses V3).
- **R7** `new` refuses while the old key is there and usable, because `rotate` keeps the values and `new` does not.
- **R2** An error in step 2 undoes the transaction and removes the new file. Nothing has changed. *(Review, 2026-12-28)* Only the answer to the commit may be
  lost: so the script asks the database first, and that question waits for a commit that is still going on. If the new key is in use there, or nobody can
  say, the file stays, and the script says so and ends with
  status 1. The file and its folder are written to the disk (`fsync`) before the transaction begins.
- **R3** If step 3 ends without the answer, the old file stays, and the script says so and ends with status 1. Running `status` later shows the
  state; `rotate` may be run again.
- **R4** Meanwhile deliveries go on (F113): the service reads the old values or the new ones, and has both keys.
- **R5** The former app secret is sealed again too. What is over is not.

## B — Boundary (check 6 grows)

- **B9** `nacl` is imported only by `app/infrastructure/vault.py`, `app/scripts/vault_keys.py` and `app/scripts/ingress_drill_setup.py`, and `app.infrastructure.vault` only as O4 says.
- **B10** The names `sealed`, `opened`, `token`, `app_secret`, `verify_token`, `private_key` join the names that no log call of the messaging code
  may mention.
- The panel has a rule of its own, in `scripts/check_communication.sh` too: `sodium_` appears in `app/Support/Vault.php` only.

## N — Never

- **N1** No plain value in the database, also not for a moment, and no way to save one unsealed.
- **N2** No private key in the database, in an image, in a dump, in `.env`, or in a service that does not need it.
  *Amended by CM-M2 (2026-12-30), 023 D-CM-54: `ai-media` has the worker's key too, for the token of each file.*
- **N3** No value, sealed or not, in a log, an answer, an error or an audit event.
- **N4** No sealed value of an access token for the public service. The database refuses it.

## L — Limitations

- **L1** Whoever controls the panel can read what is typed from then on, and can store a value of their own (`research.md` §3.1). The history shows it.
- **L2** A database backup made before the end of a secret still holds its sealed value. Without the key it says nothing. So the keys never lie
  beside a backup. *(2026-12-28)* The one exception is the host's backup of the whole disk: it holds both, so its account needs two-factor sign-in
  (`docs/runbooks/production-deployment.md`).
- **L3** A sealed box does not say who sealed it. Who may write the table is the protection.
- **L4** A former app secret counts for receiving only. The worker always uses the current one.
