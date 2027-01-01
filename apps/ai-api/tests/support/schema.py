"""Shared by the migration tests' drop-to-empty helpers (PF-M6b, PF-M3).

Drop 0015 and 0016 before users. The membership and audit foreign keys reference users, and
the catalogue, tenant seed and function survive a legacy table reset.

Revision 0014's registry and audit table reference no Telegram table, so no CASCADE in those
helpers reaches them, and its functions are not tables at all. Left behind, they make the next
`alembic upgrade head` from empty fail at 0014 with DuplicateFunction. `purge_content` is owned
by `ai_retention`; the migrator may drop it because it is that role's only member.
"""

from sqlalchemy import Connection, text

_RETENTION_DROPS = (
    "DROP FUNCTION IF EXISTS purge_content(text, integer)",
    "DROP FUNCTION IF EXISTS retention_dry_run(text)",
    "DROP VIEW IF EXISTS retention_telegram_update_verdicts",
    "DROP TABLE IF EXISTS purge_events",
    "DROP TABLE IF EXISTS retention_classes",
    # Last: the registry's generated column depends on it.
    "DROP FUNCTION IF EXISTS retention_scope_sha256("
    "text, text, text[], text, text, text, integer, text, integer)",
)


# CM-M1. The functions first: a drop by name alone works, because each name is used once.
_MESSAGING_DROPS = (
    # CM-M3 (0023): what one person was shown refers to users. The view would hold the view of
    # everybody's permissions.
    "DROP VIEW IF EXISTS conversation_holder, conversation_waiting, conversation_timeline",
    "DROP TABLE IF EXISTS conversation_reads",
    *(
        f"DROP FUNCTION IF EXISTS {name}"
        for name in (
            "inbox_pulse",
            "conversations_new_for",
            "mark_conversation_read",
            "take_stop_back",
            "mark_document",
            "cancel_outbound",
            "reply_to_conversation",
            "record_consent",
            "remove_label",
            "apply_label",
            "add_note",
            "apply_status",
            "accept_outbound",
            "enqueue_outbound",
            "set_conversation_status",
            "take_conversation",
            "assign_conversation",
            "ensure_open_conversation",
            "resolve_channel_account",
        )
    ),
    # PF-M4b (0021): the parts and connections refer to CM-M1's tables, so they go first.
    "DROP FUNCTION IF EXISTS settle_inbound_event",
    "DROP FUNCTION IF EXISTS resolve_delivery_part",
    "DROP VIEW IF EXISTS doubted_app_secrets",
    "DROP VIEW IF EXISTS channel_readiness",
    "DROP VIEW IF EXISTS open_webhook_addresses",
    # CM-M2 (0022): what Meta says refers to PF-M4b's tables, and the two views to it.
    "DROP FUNCTION IF EXISTS contact_consent_state",
    "DROP FUNCTION IF EXISTS contact_consent_history",
    "DROP TABLE IF EXISTS meta_questions, meta_connection_state, meta_numbers, meta_app_load",
    "DROP TABLE IF EXISTS inbound_event_parts, vault_checks, vault_sealed, vault_secrets, "
    "vault_keys, webhook_address_status, webhook_addresses, whatsapp_connections, channel_tokens, "
    "whatsapp_accounts, meta_app_access, meta_apps CASCADE",
    *(
        f"DROP FUNCTION IF EXISTS {name}"
        for name in (
            "vault_sealed_fits", "vault_secret_rules", "meta_app_access_fits", "refuse_change",
        )  # fmt: skip
    ),
    "DROP TABLE IF EXISTS inbound_events, channel_accounts, contacts, contact_identities, "
    "contact_consents, channel_threads, conversations, conversation_events, messages, "
    "message_attachments, outbound_messages, message_status_events, policy_decisions, "
    "message_templates, labels, conversation_labels, quick_replies, conversation_notes CASCADE",
    *(
        f"DROP FUNCTION IF EXISTS {name}"
        for name in (
            "delivery_rank", "contact_identity_hash", "assert_member", "assert_tenant",
            "channel_number_rules", "whatsapp_account_confirmed", "webhook_address_receives",
            "cancelled_is_the_end",
        )  # fmt: skip
    ),
)


def drop_retention_objects(conn: Connection) -> None:
    for statement in _RETENTION_DROPS:
        conn.execute(text(statement))


def drop_tenancy_objects(conn: Connection) -> None:
    """Drop PF-M3's objects, PF-M3.1's (0016), PF-M3.2's (0017), DE-M1a's (0018), CM-M1's (0019),
    PF-M4b's (0021), CM-M2's (0022) and CM-M3's (0023) before `users`, which they reference.

    The triggers go with their tables, so the trigger functions are dropped after them.
    """
    for statement in (
        *_MESSAGING_DROPS,
        "DROP VIEW IF EXISTS decision_label_results",
        "DROP TABLE IF EXISTS decision_labels",
        "DROP TABLE IF EXISTS label_samples",
        "DROP TABLE IF EXISTS label_strata",
        "DROP TABLE IF EXISTS label_rounds",
        "DROP FUNCTION IF EXISTS create_tenant(text, text, text, text, boolean)",
        "DROP VIEW IF EXISTS tenant_member_capabilities",
        "DROP TABLE IF EXISTS audit_events",
        "DROP TABLE IF EXISTS tenant_role_permissions",
        "DROP TABLE IF EXISTS tenant_role_capabilities",
        "DROP TABLE IF EXISTS tenant_features",
        "DROP TABLE IF EXISTS tenant_security_settings",
        "DROP TABLE IF EXISTS platform_security_settings",
        "DROP TABLE IF EXISTS tenant_memberships",
        "DROP TABLE IF EXISTS tenant_roles",
        "DROP TABLE IF EXISTS capability_roles",
        "DROP TABLE IF EXISTS capabilities",
        "DROP TABLE IF EXISTS features",
        "DROP TABLE IF EXISTS tenants",
        "DROP TABLE IF EXISTS system_health",
        "DROP FUNCTION IF EXISTS tenant_started()",
        "DROP FUNCTION IF EXISTS tenant_checked()",
        "DROP FUNCTION IF EXISTS tenant_membership_stored_role()",
    ):
        conn.execute(text(statement))
