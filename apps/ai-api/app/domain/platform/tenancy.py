"""Tenant namespaces for Redis and storage (PF-M3 C3)."""

from typing import NewType

TenantId = NewType("TenantId", int)


def _validate(tenant_id: TenantId, parts: tuple[str, ...]) -> None:
    if type(tenant_id) is not int or tenant_id < 1:
        raise ValueError("Expected a positive tenant id")
    if not parts or any(not part or ".." in part or "/" in part or ":" in part for part in parts):
        raise ValueError("Invalid tenant namespace component")


def tenant_key(tenant_id: TenantId, *parts: str) -> str:
    _validate(tenant_id, parts)
    return f"t:{tenant_id}:" + ":".join(parts)


def tenant_path(tenant_id: TenantId, *parts: str) -> str:
    _validate(tenant_id, parts)
    return f"tenants/{tenant_id}/" + "/".join(parts)
