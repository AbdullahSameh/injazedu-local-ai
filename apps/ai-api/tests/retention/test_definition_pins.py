"""Pin the exact database definitions reviewed for telegram_update_preserved v1 (R7)."""

from hashlib import sha256

from sqlalchemy import Engine, text

# T742: pinned 2026-12-14 from injaz_ai_test at revision 0014 (Postgres 16); research.md §3.
TELEGRAM_UPDATE_PRESERVED_V1_SHA256 = (
    "fc64a24e6244932bae4722582cedd08a31cf1f4a9342cc12a8de8a813d1cdf3c"
)
PURGE_CONTENT_SHA256 = "3b23b12c4a3c01f98904e996921bb0f4ef526ea9448655ba83d1e5a7092d6a6e"


def test_telegram_update_preserved_v1(migrator_engine: Engine) -> None:
    with migrator_engine.connect() as conn:
        precondition = conn.execute(
            text("""
                SELECT precondition, precondition_version FROM retention_classes
                WHERE key = 'telegram_update_payloads'
            """)
        ).one()
        definition = conn.execute(
            text("SELECT pg_get_viewdef('retention_telegram_update_verdicts'::regclass, true)")
        ).scalar_one()
    digest = sha256(definition.encode("utf-8")).hexdigest()
    assert precondition == ("telegram_update_preserved", 1) and (
        digest == TELEGRAM_UPDATE_PRESERVED_V1_SHA256
    ), (
        f"Verdict view SHA-256 {digest}, registry {tuple(precondition)}. A changed definition "
        "requires a new precondition_version, new approval and first-run confirmation."
    )


def test_purge_content_body(migrator_engine: Engine) -> None:
    with migrator_engine.connect() as conn:
        body = conn.execute(
            text("""
                SELECT prosrc FROM pg_proc
                WHERE oid = 'public.purge_content(text,integer)'::regprocedure
            """)
        ).scalar_one()
    digest = sha256(body.encode("utf-8")).hexdigest()
    assert digest == PURGE_CONTENT_SHA256, (
        f"purge_content SHA-256 {digest}. Body changes require a deliberate pin update in review."
    )
