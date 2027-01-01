"""One address with a key pair and secrets of its own, for the drill's database (PF-M4b; specs/022
contracts/webhook-addresses.md G9).

`scripts/prod/ingress-drill.sh` runs it in a container without network and without a login. It
writes the key and the three values that the drill needs into files, and the rows as SQL to its
output. Nothing here reads the real database or the real keys.
"""

from __future__ import annotations

import secrets
import sys
from pathlib import Path

from nacl.public import PrivateKey, SealedBox

from app.infrastructure.vault import name_of

READER = "ingress"


def _write(path: Path, value: str) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.write_text(value)
    path.chmod(0o600)


def prepare(folder: Path) -> str:
    """`folder` gets `vault/ingress/<name>.key` and `address/{path,app_secret,verify_token}`."""
    key = PrivateKey.generate()
    public = bytes(key.public_key)
    name = name_of(public)
    _write(folder / "vault" / READER / f"{name}.key", bytes(key).hex())
    in_path = secrets.token_hex(16)
    values = {"app_secret": secrets.token_hex(24), "verify_token": secrets.token_hex(24)}
    _write(folder / "address" / "path", f"/webhooks/whatsapp_cloud/{in_path}")
    lines = [
        f"INSERT INTO vault_keys (reader, name, public_key)"
        f" VALUES ('{READER}', '{name}', '\\x{public.hex()}');",
        "INSERT INTO meta_apps (meta_app_id, name) VALUES ('1000000000', 'Drill');",
        f"INSERT INTO webhook_addresses (app_id, path_key) SELECT id, '{in_path}' FROM meta_apps;",
    ]
    owner = {"app_secret": ("app_id", "meta_apps"), "verify_token": ("address_id",
             "webhook_addresses")}  # fmt: skip
    for kind, value in values.items():
        _write(folder / "address" / kind, value)
        column, table = owner[kind]
        box = SealedBox(key.public_key).encrypt(value.encode()).hex()
        lines += [
            f"INSERT INTO vault_secrets (kind, {column}, fingerprint)"
            f" SELECT '{kind}', id, '00000000' FROM {table};",
            f"INSERT INTO vault_sealed (secret_id, key_id, sealed)"
            f" SELECT s.id, k.id, '\\x{box}' FROM vault_secrets s, vault_keys k"
            f" WHERE s.kind = '{kind}';",
        ]
    # An address receives only after its service has opened both secrets (023 FR-1513), and here
    # no service runs yet.
    lines += [
        "INSERT INTO vault_checks (secret_id, reader, opens, checked_at)"
        " SELECT id, 'ingress', true, now() FROM vault_secrets;",
        "UPDATE webhook_addresses SET receiving = true;",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    print(prepare(Path(sys.argv[1])))
