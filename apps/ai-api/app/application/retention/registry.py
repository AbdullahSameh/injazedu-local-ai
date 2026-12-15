"""Read the registry for reporting. The database rechecks R3 on every purge call."""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.models_retention import retention_classes


@dataclass(frozen=True)
class RetentionClass:
    key: str
    action: str
    enabled: bool
    scope_sha256: str
    scope_approved_sha256: str | None
    first_run_confirmed_sha256: str | None

    @property
    def not_runnable_reason(self) -> str | None:
        if self.action != "purge":
            return "not_purge_class"
        if not self.enabled:
            return "not_enabled"
        if self.scope_approved_sha256 != self.scope_sha256:
            return "scope_not_approved"
        if self.first_run_confirmed_sha256 != self.scope_sha256:
            return "first_run_not_confirmed"
        return None

    @property
    def runnable(self) -> bool:
        return self.not_runnable_reason is None


async def read_classes(session: AsyncSession) -> list[RetentionClass]:
    c = retention_classes.c
    rows = await session.execute(
        select(
            c.key,
            c.action,
            c.enabled_at.is_not(None).label("enabled"),
            c.scope_sha256,
            c.scope_approved_sha256,
            c.first_run_confirmed_sha256,
        ).order_by(c.key)
    )
    return [RetentionClass(**row) for row in rows.mappings()]
