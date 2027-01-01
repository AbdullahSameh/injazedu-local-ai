"""The schema conformance checker (PF-M3 D-PF-53, multi-tenant §5 rule 7, contracts/tenancy.md G).

`conformance_violations(conn)` reads the catalogue and returns one line per broken rule, naming the
table and the rule. Every table in `public` is checked unless it is on the platform list or the
legacy allowlist, so a new table is checked by default.

- Rule 1: `tenant_id bigint NOT NULL` referencing `tenants`, `UNIQUE (tenant_id, id)`, and every
  foreign key to a table off the platform list composite with `tenant_id` first on both sides.
- Rule 2: every index but the primary key and `GLOBAL_KEYS` leads with `tenant_id`.
- Rule 3: a declared append-only table refuses UPDATE, DELETE and TRUNCATE to both runtime roles.
- Rule 8: every text-like or JSON column is registered in `retention_classes` or on the kept list.

After PF-M5 the checker also requires row-level security and its policy (multi-tenant §5 rule 7).
"""

from collections.abc import Mapping, Set

from sqlalchemy import Connection, text

# MTD-04: platform-level tables, never tenant-owned.
# Amended by PF-M4b (2026-12-28), data-model §1…§3: a Meta app may serve several organisations, a
# stranger's call to a webhook address names none, and the vault's keys and sealed values are read
# only by the two services that hold a private key.
# Amended by CM-M2 (2026-12-30), data-model §1: the load of an app, which may serve several.
PLATFORM_TABLES = frozenset(
    {
        "alembic_version",
        "capabilities",
        "capability_roles",
        "features",
        "inbound_events",
        "meta_app_load",
        "meta_apps",
        "model_profiles",
        "model_runs",
        "platform_security_settings",
        "purge_events",
        "retention_classes",
        "system_health",
        "tenants",
        "users",
        "vault_checks",
        "vault_keys",
        "vault_sealed",
        "webhook_address_status",
        "webhook_addresses",
    }
)

# G2: every table of revisions 0001–0014 not on the platform list. Frozen; it only shrinks, as
# PF-M7 makes each one tenant-owned. Never add a table here.
LEGACY_TABLES = frozenset(
    {
        "alert_rules",
        "alerts",
        "attention_items",
        "ingestion_gaps",
        "ingestion_state",
        "message_attention_attempts",
        "message_attention_judgements",
        "message_classification_attempts",
        "message_classifications",
        "moderation_actions",
        "moderation_incidents",
        "moderator_group_assignments",
        "moderators",
        "telegram_chats",
        "telegram_messages",
        "telegram_updates",
        "telegram_users",
    }
)

# Rule 3 (R-7): tables whose revision revokes UPDATE, DELETE and TRUNCATE from the runtime roles.
# Amended by DE-M1a (2026-12-25), FR-1117: labels, and the sample they belong to.
# Amended by CM-M1 (2026-12-26), FR-1232: consents, events, messages, statuses and decisions.
APPEND_ONLY_TABLES = frozenset(
    {
        "audit_events",
        "contact_consents",
        "conversation_events",
        "decision_labels",
        "label_samples",
        "label_strata",
        "message_status_events",
        "messages",
        "policy_decisions",
    }
)

# Rule 2's only exceptions: unique keys across all organisations, each with its reason (CM-M1
# D-CM-15). A new one is a reviewed entry here.
GLOBAL_KEYS: Mapping[str, str] = {
    "uq_channel_account_route": (
        "MTD-03: one account belongs to one organisation in the system. On WhatsApp (PF-M4b) it is"
        " uq_whatsapp_account_confirmed."
    ),
    # PF-M4b (2026-12-28).
    "uq_whatsapp_account_confirmed": (
        "FR-1406, MTD-03, D-PF-161: a confirmed WhatsApp account is one organisation's for ever."
    ),
    # CM-M2 (2026-12-30).
    "uq_channel_number_confirmed": (
        "FR-1506: a number that Meta lists belongs to one organisation until that one disconnects"
        " it."
    ),
    "uq_inbound_event_part": (
        "D-PF-154: a place of a delivery goes to one organisation, and to it once."
    ),
}

# `tenant_id` may be NULL (a platform act) but must still reference `tenants`.
# Amended by PF-M4b (2026-12-28): the secrets of a platform app belong to no organisation.
TENANT_OR_PLATFORM_TABLES = frozenset({"audit_events", "vault_secrets"})

# Rule 8: text-like or JSON columns kept without a retention class, each with its reason. A new
# exception is a reviewed entry here, as a purge is a reviewed row in `retention_classes`.
KEPT_COLUMNS: Mapping[tuple[str, str], str] = {
    ("tenant_memberships", "role"): "Closed vocabulary (CHECK owner, admin, agent).",
    ("tenant_memberships", "status"): "Closed vocabulary (CHECK active, ended).",
    ("tenant_role_permissions", "capability_key"): "A catalogue key, by foreign key; no free text.",
    ("tenant_role_permissions", "role"): "Closed vocabulary (admin, agent), by foreign key.",
    ("tenant_roles", "template"): "Closed vocabulary (CHECK owner, admin, agent, ...).",
    ("tenant_roles", "name"): (
        "A role's name, written by its organisation. Kept so that old memberships still show it; "
        "audit events record a role by id, never by name."
    ),
    ("tenant_role_capabilities", "capability_key"): (
        "A catalogue key, by foreign key; no free text."
    ),
    ("tenant_features", "feature_key"): "A feature key, by foreign key; no free text.",
    ("audit_events", "action"): "An action name chosen by code (CHECK a.b), never user input.",
    ("audit_events", "actor_kind"): "Closed vocabulary (CHECK user, system, ai).",
    ("audit_events", "subject_type"): "A subject type named by code (contracts/tenancy.md U3).",
    ("audit_events", "metadata"): (
        "Ids, role names and capability keys only, allowlisted by each writer (U2, U3). "
        "The audit record is kept; no purge is defined for it in PF-M3."
    ),
    # DE-M1a (2026-12-25), D-DE-15: ids, numbers and closed words only, so labels are kept.
    ("label_rounds", "policy"): "Closed vocabulary (CHECK D_prime).",
    ("label_rounds", "status"): "Closed vocabulary (CHECK requested, ready, failed, closed).",
    ("label_rounds", "failure"): "Closed vocabulary (CHECK nothing_to_label, error).",
    ("label_strata", "stratum"): "Closed vocabulary (CHECK open_mention, open_exchange, ...).",
    ("label_samples", "subject_type"): "Closed vocabulary (CHECK telegram_burst).",
    ("decision_labels", "kind"): "Closed vocabulary (CHECK label, settlement).",
    ("decision_labels", "needs_team"): "Closed vocabulary (CHECK yes, no, unclear).",
    ("decision_labels", "function"): "Closed vocabulary (CHECK asking, discussion, ...).",
    ("decision_labels", "addressee"): "Closed vocabulary (CHECK the_team, a_member, ...).",
    # CM-M1 (2026-12-26), FR-1233: configuration, closed words, codes and ids. Every column with a
    # person's words, name or address is registered in `retention_classes` by `0019`.
    ("channel_accounts", "provider"): "Closed vocabulary (CHECK whatsapp_cloud, messenger, ...).",
    ("channel_accounts", "external_id"): (
        "The provider's id of the organisation's own number, Page or bot."
    ),
    ("channel_accounts", "display_name"): (
        "The organisation's own name for its number. Configuration."
    ),
    ("channel_accounts", "status"): "Closed vocabulary (CHECK active, paused, ...).",
    ("channel_accounts", "timezone"): "A time zone name. Configuration.",
    ("contact_identities", "kind"): "Closed vocabulary (CHECK wa_bsuid, wa_id, phone, ...).",
    ("contact_identities", "value_hash"): "Generated from `value`, and empty once the value is.",
    ("contact_consents", "purpose"): "Closed vocabulary (CHECK service, utility, marketing).",
    ("contact_consents", "action"): "Closed vocabulary (CHECK opt_in, opt_out, cleared).",
    ("contact_consents", "source"): "Closed vocabulary (CHECK keyword, agent, ...).",
    ("contact_consents", "evidence_ref"): "An id such as `message:812` (CHECK). The proof is kept.",
    ("conversations", "status"): "Closed vocabulary (CHECK open, pending, resolved).",
    ("conversations", "priority"): "Closed vocabulary (CHECK normal, high).",
    ("conversation_events", "kind"): "Closed vocabulary (CHECK opened, reopened, ...).",
    ("conversation_events", "actor_kind"): "Closed vocabulary (CHECK customer, user, system).",
    ("conversation_events", "payload"): "Ids and fixed words only (020 data-model §3).",
    ("messages", "direction"): "Closed vocabulary (CHECK in, out).",
    ("messages", "provider_message_id"): (
        "The provider's id: the key of a message and its statuses. Never logged (F71)."
    ),
    ("messages", "kind"): "Closed vocabulary (CHECK text, image, ...).",
    ("messages", "origin"): "Closed vocabulary (CHECK customer, agent, ...).",
    ("message_attachments", "provider_media_id"): (
        "The provider's id of a file. It expires with the file there."
    ),
    ("message_attachments", "mime_type"): "A media type.",
    ("message_attachments", "sha256"): "A hash of the file.",
    ("message_attachments", "download_state"): "Closed vocabulary (CHECK pending, stored, ...).",
    ("message_attachments", "last_error"): "A code (CHECK), never a sentence.",
    ("message_attachments", "sensitive_kind"): "Closed vocabulary (CHECK identity_document, ...).",
    ("outbound_messages", "origin"): "Closed vocabulary (CHECK agent, auto_fixed, ...).",
    ("outbound_messages", "purpose"): "Closed vocabulary (CHECK service, utility, marketing).",
    ("outbound_messages", "kind"): "Closed vocabulary (CHECK text, media, template).",
    ("outbound_messages", "media_mime_type"): "A media type.",
    ("outbound_messages", "send_state"): "Closed vocabulary (CHECK queued, sending, ...).",
    ("outbound_messages", "delivery_state"): "Closed vocabulary (CHECK none, sent, ...).",
    ("outbound_messages", "provider_message_id"): (
        "The provider's id: the key of its statuses. Never logged (F71)."
    ),
    ("outbound_messages", "error_code"): "A code (CHECK), never a sentence.",
    ("message_status_events", "provider_message_id"): (
        "The provider's id: the key of a status. Never logged (F71)."
    ),
    ("message_status_events", "status"): "Closed vocabulary (CHECK sent, delivered, read, failed).",
    ("message_status_events", "error_code"): "A code (CHECK), never a sentence.",
    ("message_status_events", "pricing"): (
        "The provider's price category of a message. No personal data."
    ),
    ("policy_decisions", "policy_version"): "A version named by code.",
    ("policy_decisions", "verdict"): "Closed vocabulary (CHECK allow, deny, ...).",
    ("policy_decisions", "rule_codes"): "Rule codes named by code.",
    ("policy_decisions", "facts"): "Yes/no facts and fixed words (messaging-policy.md F1, F2).",
    ("message_templates", "name"): "The organisation's template. Configuration.",
    ("message_templates", "language"): "A language code.",
    ("message_templates", "category"): "Closed vocabulary (CHECK utility, marketing, ...).",
    ("message_templates", "status"): "A status word of the provider, as a code (CHECK).",
    ("message_templates", "components"): (
        "The organisation's template text, with placeholders. Configuration."
    ),
    ("message_templates", "quality"): "A rating word of the provider, as a code (CHECK).",
    ("labels", "name"): "The organisation's label. Configuration.",
    ("labels", "color"): "A colour name. Configuration.",
    ("quick_replies", "title"): "The organisation's saved answer. Configuration.",
    ("quick_replies", "body"): "The organisation's saved answer. Configuration.",
    # PF-M4b (2026-12-28): configuration, closed words and ids. No column holds a secret in the
    # clear, and a sealed value is `bytea` in a platform table.
    ("whatsapp_accounts", "waba_id"): (
        "The provider's id of the organisation's own business account. Configuration."
    ),
    ("whatsapp_accounts", "name"): "The organisation's own name for its account. Configuration.",
    ("whatsapp_accounts", "confirmed_by"): "Closed vocabulary (CHECK super_admin, meta).",
    ("vault_secrets", "kind"): "Closed vocabulary (CHECK app_secret, verify_token, access_token).",
    ("vault_secrets", "fingerprint"): (
        "Eight hex digits of a hash, to tell two values apart. Never a value."
    ),
    ("vault_secrets", "end_reason"): "Closed vocabulary (CHECK replaced, leaked, ...).",
    ("inbound_event_parts", "business_account"): (
        "The provider's id of the organisation's own business account, as the delivery names it."
    ),
    ("inbound_event_parts", "account"): (
        "The provider's id of the organisation's own number, as the delivery names it."
    ),
    ("inbound_event_parts", "state"): "Closed vocabulary (CHECK pending, processed, ...).",
    ("inbound_event_parts", "process_error"): "A code (CHECK), never a sentence.",
    # CM-M2 (2026-12-30), data-model §6: Meta's codes, and what the organisation itself has written
    # in Meta: its numbers, names and templates. A customer's file and its name are registered.
    ("contact_identities", "retired_reason"): "Closed vocabulary (CHECK changed, taken).",
    ("messages", "unsupported_type"): "A type word of the provider, as a code (CHECK).",
    ("outbound_messages", "provider_media_id"): (
        "The provider's id of our own file. It expires with the file there."
    ),
    ("outbound_messages", "waiting_rule"): "A rule code named by code (CHECK).",
    ("message_templates", "meta_template_id"): "The provider's id of the template.",
    ("message_templates", "value_form"): "Closed vocabulary (CHECK positional, named, none).",
    ("message_templates", "content_hash"): "A hash of the organisation's own template.",
    ("channel_tokens", "renewal_code"): "A code (CHECK), never a sentence.",
    ("meta_questions", "kind"): "Closed vocabulary (CHECK connection, subscribe, ...).",
    ("meta_questions", "code"): "A code (CHECK), never a sentence.",
    ("meta_questions", "details"): "Codes only (CHECK), for example the missing rights.",
    ("meta_questions", "sealed_pin"): (
        "Sealed for the worker, and emptied before the call (CHECK, D-CM-49)."
    ),
    ("meta_connection_state", "waba_id"): (
        "The provider's id of the organisation's own business account."
    ),
    ("meta_connection_state", "code"): "A code (CHECK), never a sentence.",
    ("meta_connection_state", "tried_code"): "A code (CHECK), never a sentence.",
    ("meta_connection_state", "name"): "The organisation's own name for its account in Meta.",
    ("meta_connection_state", "ownership_type"): "A word of the provider, as a code (CHECK).",
    ("meta_connection_state", "review_status"): "A word of the provider, as a code (CHECK).",
    ("meta_connection_state", "verification_status"): "A word of the provider, as a code (CHECK).",
    ("meta_connection_state", "blocked_reason"): "A code (CHECK), never a sentence.",
    ("meta_numbers", "external_id"): "The provider's id of the organisation's own number.",
    ("meta_numbers", "display_phone"): "The organisation's own phone number.",
    ("meta_numbers", "verified_name"): "The organisation's own name for its number in Meta.",
    ("meta_numbers", "status"): "A word of the provider, as a code (CHECK).",
    ("meta_numbers", "host_platform"): "A word of the provider, as a code (CHECK).",
    ("meta_numbers", "quality"): "Closed vocabulary (CHECK GREEN, YELLOW, RED, UNKNOWN).",
    ("meta_numbers", "blocked_reason"): "A code (CHECK), never a sentence.",
}

RUNTIME_ROLES = ("ai_app", "ai_control")

_TABLES = text("""
    SELECT c.oid, c.relname
    FROM pg_class c
    WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r', 'p')
      AND NOT c.relispartition
    ORDER BY c.relname
""")

_TENANT_COLUMN = text("""
    SELECT a.attnum, a.attnotnull, format_type(a.atttypid, a.atttypmod) AS type
    FROM pg_attribute a
    WHERE a.attrelid = CAST(:oid AS oid) AND a.attname = 'tenant_id' AND NOT a.attisdropped
""")

_REFERENCES_TENANTS = text("""
    SELECT EXISTS (
        SELECT FROM pg_constraint
        WHERE contype = 'f' AND conrelid = CAST(:oid AS oid) AND confrelid = 'tenants'::regclass
          AND conkey = ARRAY[:attnum]::int2[]
    )
""")

_UNIQUE_TENANT_ID = text("""
    SELECT EXISTS (
        SELECT FROM pg_index i
        WHERE i.indrelid = CAST(:oid AS oid) AND i.indisunique
          AND i.indpred IS NULL AND i.indexprs IS NULL
          AND i.indnkeyatts = 2
          AND (SELECT array_agg(a.attname::text ORDER BY k.ord)
               FROM unnest(i.indkey::int2[]) WITH ORDINALITY AS k(attnum, ord)
               JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = k.attnum
               WHERE k.ord <= 2) = ARRAY['tenant_id', 'id']
    )
""")

_FOREIGN_KEYS = text("""
    SELECT con.conname, p.relname AS parent,
           (SELECT a.attname FROM pg_attribute a
            WHERE a.attrelid = con.conrelid AND a.attnum = con.conkey[1]) AS child_first,
           (SELECT a.attname FROM pg_attribute a
            WHERE a.attrelid = con.confrelid AND a.attnum = con.confkey[1]) AS parent_first
    FROM pg_constraint con
    JOIN pg_class p ON p.oid = con.confrelid
    WHERE con.contype = 'f' AND con.conrelid = CAST(:oid AS oid)
    ORDER BY con.conname
""")

_INDEXES = text("""
    SELECT ic.relname AS name, i.indkey[0] AS first_attnum
    FROM pg_index i
    JOIN pg_class ic ON ic.oid = i.indexrelid
    WHERE i.indrelid = CAST(:oid AS oid) AND NOT i.indisprimary
    ORDER BY ic.relname
""")

_APPEND_ONLY_PRIVILEGES = text("""
    SELECT has_any_column_privilege(:role, CAST(:oid AS oid), 'UPDATE') AS "UPDATE",
           has_table_privilege(:role, CAST(:oid AS oid), 'DELETE') AS "DELETE",
           has_table_privilege(:role, CAST(:oid AS oid), 'TRUNCATE') AS "TRUNCATE"
""")

_TEXT_LIKE_COLUMNS = text("""
    SELECT a.attname
    FROM pg_attribute a
    JOIN pg_type t ON t.oid = a.atttypid
    LEFT JOIN pg_type e ON e.oid = t.typelem AND t.typcategory = 'A'
    WHERE a.attrelid = CAST(:oid AS oid) AND a.attnum > 0 AND NOT a.attisdropped
      AND (t.typcategory = 'S' OR t.typname IN ('json', 'jsonb', 'bytea')
           OR e.typcategory = 'S' OR e.typname IN ('json', 'jsonb', 'bytea'))
    ORDER BY a.attnum
""")

_COLUMN_EXISTS = text("""
    SELECT EXISTS (
        SELECT FROM pg_attribute
        WHERE attrelid = CAST(:oid AS oid) AND attname = :column AND attnum > 0 AND NOT attisdropped
    )
""")

_REGISTERED_COLUMNS = text("""
    SELECT table_name, unnest(columns) AS column_name FROM retention_classes
""")


def conformance_violations(
    conn: Connection,
    *,
    append_only: Set[str] = APPEND_ONLY_TABLES,
    kept: Mapping[tuple[str, str], str] = KEPT_COLUMNS,
) -> list[str]:
    tables = {name: oid for oid, name in conn.execute(_TABLES)}
    violations = [
        f"{name}: legacy allowlist names a missing table"
        for name in sorted(LEGACY_TABLES - tables.keys())
    ]
    violations += [
        f"{name}: append-only list names a missing table"
        for name in sorted(append_only - tables.keys())
    ]
    registered = {(row.table_name, row.column_name) for row in conn.execute(_REGISTERED_COLUMNS)}
    tenant_attnums = {
        name: conn.execute(_TENANT_COLUMN, {"oid": oid}).one_or_none()
        for name, oid in tables.items()
    }

    checked = sorted(tables.keys() - PLATFORM_TABLES - LEGACY_TABLES)
    for name in checked:
        oid = tables[name]
        violations += _rule_1(conn, name, oid, tenant_attnums)
        violations += _rule_2(conn, name, oid, tenant_attnums[name])
        if name in append_only:
            violations += _rule_3(conn, name, oid)
        for column in conn.scalars(_TEXT_LIKE_COLUMNS, {"oid": oid}):
            if (name, column) not in registered and (name, column) not in kept:
                violations.append(
                    f"{name}: rule 8: column {column} is neither registered in "
                    "retention_classes nor on the kept list"
                )

    for table, column in sorted(kept):
        if table not in checked or not conn.scalar(
            _COLUMN_EXISTS, {"oid": tables[table], "column": column}
        ):
            violations.append(f"{table}: kept list names {column}, not a checked column")
    return violations


def _rule_1(conn: Connection, name: str, oid: int, tenant_attnums: Mapping) -> list[str]:
    tenant = tenant_attnums[name]
    if tenant is None:
        return [f"{name}: rule 1: no tenant_id column"]

    found = []
    if tenant.type != "bigint":
        found.append(f"{name}: rule 1: tenant_id is {tenant.type}, not bigint")
    if not tenant.attnotnull and name not in TENANT_OR_PLATFORM_TABLES:
        found.append(f"{name}: rule 1: tenant_id is nullable")
    if not conn.scalar(_REFERENCES_TENANTS, {"oid": oid, "attnum": tenant.attnum}):
        found.append(f"{name}: rule 1: tenant_id does not reference tenants")
    if not conn.scalar(_UNIQUE_TENANT_ID, {"oid": oid}):
        found.append(f"{name}: rule 1: no UNIQUE (tenant_id, id)")
    for fk in conn.execute(_FOREIGN_KEYS, {"oid": oid}):
        if fk.parent in PLATFORM_TABLES:
            continue
        if (fk.child_first, fk.parent_first) != ("tenant_id", "tenant_id"):
            found.append(
                f"{name}: rule 1: foreign key {fk.conname} to {fk.parent} is not composite "
                "with tenant_id first"
            )
    return found


def _rule_2(conn: Connection, name: str, oid: int, tenant) -> list[str]:
    attnum = tenant.attnum if tenant is not None else None
    return [
        f"{name}: rule 2: index {index.name} does not lead with tenant_id"
        for index in conn.execute(_INDEXES, {"oid": oid})
        if index.first_attnum != attnum and index.name not in GLOBAL_KEYS
    ]


def _rule_3(conn: Connection, name: str, oid: int) -> list[str]:
    found = []
    for role in RUNTIME_ROLES:
        allowed = conn.execute(_APPEND_ONLY_PRIVILEGES, {"role": role, "oid": oid}).mappings().one()
        found += [
            f"{name}: rule 3: {role} may {privilege} an append-only table"
            for privilege, granted in allowed.items()
            if granted
        ]
    return found
