"""The keys that open the channels' secrets (PF-M4b; specs/022 contracts/vault.md K, R).

Run through scripts/vault_keys.sh, in the migrate container with the migrator's login. Each reader's
folder is mounted below /vault. It prints names, dates and counts, and never a private half.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

from nacl.public import PrivateKey, PublicKey, SealedBox
from sqlalchemy import Connection, Row, create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from app.infrastructure.vault import CannotOpen, KeyRing, name_of, read_key

READERS = ("ingress", "worker")
ROOT = Path("/vault")
# The kinds of secret that each reader opens (contract S1).
KINDS = {"ingress": ["app_secret", "verify_token"], "worker": ["app_secret", "access_token"]}
# A report from before this may still speak of the old values: the public service uses its list for
# 30 seconds at most (contracts/webhook-addresses.md V3).
REPORT_AFTER = timedelta(seconds=30)
WAIT_S = 180
ASK_EVERY_S = 5
# How long the question whether a commit was finished waits for it.
COMMIT_WAIT_S = 60


class Refusal(Exception):
    """Safe for the operator: it names files, ids and commands, never a value."""


@contextmanager
def _transaction() -> Iterator[Connection]:
    url = os.getenv("MIGRATOR_DATABASE_URL", "").strip()
    if not url:
        raise Refusal("MIGRATOR_DATABASE_URL is required")
    engine = create_engine(url, hide_parameters=True)
    try:
        with engine.begin() as conn:
            if conn.scalar(text("SELECT to_regclass('vault_keys')")) is None:
                raise Refusal("this database is older than 0021: deploy first")
            yield conn
    finally:
        engine.dispose()


def _folder(root: Path, reader: str) -> Path:
    folder = root / reader
    if not folder.is_dir():
        raise Refusal(f"there is no folder for {reader}: run prepare first")
    if folder.stat().st_mode & 0o077:
        raise Refusal(f"others may read the folder of {reader}: it must have mode 700")
    return folder


def _current(conn: Connection, reader: str) -> Row[tuple[int, str, datetime]] | None:
    return conn.execute(
        text("""
        SELECT id, name, created_at FROM vault_keys WHERE reader = :r AND retired_at IS NULL
        """),
        {"r": reader},
    ).one_or_none()


@contextmanager
def _new_file(folder: Path) -> Iterator[PrivateKey]:
    """R1, R2: the file of a new pair, on the disk before anything is sealed for it. It is gone
    again if the work with it fails, unless the database has the key: the answer to a commit can get
    lost, and without the file every value would be lost with it. The commit may still be going on,
    so the question waits for whoever writes keys, and without an answer the file stays."""
    key = PrivateKey.generate()
    name = name_of(bytes(key.public_key))
    path = folder / f"{name}.key"
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
        file.write(bytes(key).hex())
        file.flush()
        os.fsync(file.fileno())
    _sync(folder)
    try:
        yield key
    except BaseException as exc:
        try:
            with _transaction() as conn:
                conn.execute(text(f"SET LOCAL lock_timeout = '{COMMIT_WAIT_S}s'"))
                conn.execute(text("LOCK TABLE vault_keys IN SHARE MODE"))
                known = conn.scalar(
                    text("SELECT EXISTS (SELECT FROM vault_keys WHERE name = :n)"), {"n": name}
                )
        except (SQLAlchemyError, OSError, Refusal):
            known = None
        if known is False:
            path.unlink(missing_ok=True)
            raise
        raise Refusal(
            f"failed ({type(exc).__name__}), and the key {name} "
            + ("is in use" if known else "may be in use")
            + ": its file stays. Look with status"
        ) from None


def _sync(folder: Path) -> None:
    """The folder's own entry for a new file."""
    fd = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _register(conn: Connection, reader: str, public: PublicKey, action: str) -> int:
    name = name_of(bytes(public))
    key_id = conn.execute(
        text("""
        INSERT INTO vault_keys (reader, name, public_key) VALUES (:r, :n, :p) RETURNING id
        """),
        {"r": reader, "n": name, "p": bytes(public)},
    ).scalar_one()
    conn.execute(
        text("""
        INSERT INTO audit_events (tenant_id, actor_kind, action, subject_type, subject_id, metadata)
        VALUES (NULL, 'system', :action, 'vault_key', :id, CAST(:metadata AS jsonb))
        """),
        {"action": action, "id": key_id, "metadata": json.dumps({"reader": reader})},
    )
    return int(key_id)


def create(root: Path) -> int:
    folders = {reader: _folder(root, reader) for reader in READERS}
    for reader, folder in folders.items():
        with _transaction() as conn:
            found = _current(conn, reader)
        if found is not None:
            print(f"{reader}: has the key {found.name}; nothing changed")
            continue
        with _new_file(folder) as key, _transaction() as conn:
            _register(conn, reader, key.public_key, "vault_key.created")
        print(f"{reader}: created the key {name_of(bytes(key.public_key))}")
    return 0


def status(root: Path) -> int:
    """0 only when every reader has a key and can open what is sealed for it."""
    good = True
    for reader in READERS:
        folder = _folder(root, reader)
        with _transaction() as conn:
            key = _current(conn, reader)
            if key is None:
                print(f"{reader}: no key yet; run create")
                good = False
                continue
            sealed, asked, opened = _counts(conn, key.id, reader)
        usable = read_key(folder / f"{key.name}.key") is not None
        good = good and usable and asked == opened
        print(
            f"{reader}: key {key.name} of {key.created_at:%Y-%m-%d}, its file is "
            f"{'there' if usable else 'MISSING or not usable'}; {sealed} values are sealed for it, "
            f"its service looks at {asked}, and said in the last 5 minutes that it opens {opened}"
        )
        others = {path.stem for path in folder.glob("*.key")} - {key.name}
        if others:
            print(f"{reader}: files of other keys: {', '.join(sorted(others))}")
    return 0 if good else 1


def _counts(
    conn: Connection, key_id: int, reader: str, since: datetime | None = None
) -> tuple[int, int, int]:
    """How many values are sealed for a key, how many of them its service looks at, and how many of
    those it says it can open. The public service sees no address that is off (contract C3)."""
    row = conn.execute(
        text("""
        SELECT count(*), count(*) FILTER (WHERE asked), count(*) FILTER (WHERE asked AND c.opens
            AND c.checked_at > coalesce(:since, now() - interval '5 minutes'))
        FROM vault_sealed v
        CROSS JOIN LATERAL (SELECT :r <> 'ingress' OR v.secret_id IN (
            SELECT secret_id FROM open_webhook_addresses) AS asked) a
        JOIN vault_secrets s ON s.id = v.secret_id AND s.ended_at IS NULL
         AND (s.valid_until IS NULL OR s.valid_until > now())
        LEFT JOIN vault_checks c ON c.secret_id = v.secret_id AND c.reader = :r
        WHERE v.key_id = :k
        """),
        {"k": key_id, "r": reader, "since": since},
    ).one()
    return int(row[0]), int(row[1]), int(row[2])


def rotate(root: Path, reader: str, sleep: Callable[[float], None] = time.sleep) -> int:
    folder = _folder(root, reader)
    keys = KeyRing(folder)
    with _new_file(folder) as key, _transaction() as conn:
        # A secret that is being saved is either in the table before this, or waits, is refused for
        # the retired key and is sealed again by the panel (research F113).
        conn.execute(text("LOCK TABLE vault_sealed IN SHARE ROW EXCLUSIVE MODE"))
        old = _current(conn, reader)
        if old is None:
            raise Refusal(f"{reader} has no key yet: run create")
        if read_key(folder / f"{old.name}.key") is None:
            raise Refusal(f"the file of the key {old.name} is missing or not usable: run new")
        conn.execute(
            text("UPDATE vault_keys SET retired_at = now() WHERE id = :id"), {"id": old.id}
        )
        new_id = _register(conn, reader, key.public_key, "vault_key.rotated")
        count = _seal_again(conn, keys, old.id, old.name, new_id, SealedBox(key.public_key))
        changed_at = conn.scalar(text("SELECT clock_timestamp()"))
        assert isinstance(changed_at, datetime)
    name = name_of(bytes(key.public_key))
    print(f"{reader}: the key is now {name}; {count} values are sealed for it")
    if not _confirmed(new_id, reader, changed_at + REPORT_AFTER, sleep):
        print(
            f"{reader}: its service has not said that it opens all of them. The file of the old "
            f"key {old.name} stays. Look with status; rotate may be run again."
        )
        return 1
    _remove_retired_files(folder, reader)
    print(f"{reader}: its service opens all of them; the file of the old key is removed")
    return 0


def _seal_again(
    conn: Connection,
    keys: KeyRing,
    old_id: int,
    old_name: str,
    new_id: int,
    box: SealedBox[PublicKey],
) -> int:
    count = 0
    rows = conn.execute(
        text("""
        SELECT v.secret_id, v.sealed,
               s.ended_at IS NULL AND (s.valid_until IS NULL OR s.valid_until > now()) AS counts
        FROM vault_sealed v JOIN vault_secrets s ON s.id = v.secret_id
        WHERE v.key_id = :old ORDER BY v.secret_id
        """),
        {"old": old_id},
    ).all()
    for row in rows:
        if not row.counts:  # R5: what is over is not sealed again.
            continue
        try:
            value = keys.open(old_name, bytes(row.sealed))
        except CannotOpen:
            raise Refusal(
                f"the secret {row.secret_id} cannot be opened: replace or revoke it first"
            ) from None
        conn.execute(
            text("INSERT INTO vault_sealed (secret_id, key_id, sealed) VALUES (:s, :k, :v)"),
            {"s": row.secret_id, "k": new_id, "v": box.encrypt(value)},
        )
        count += 1
    conn.execute(text("DELETE FROM vault_sealed WHERE key_id = :old"), {"old": old_id})
    return count


def _confirmed(
    key_id: int, reader: str, since: datetime, sleep: Callable[[float], None]
) -> bool:
    """R1, step 3."""
    for attempt in range(WAIT_S // ASK_EVERY_S + 1):
        if attempt:
            sleep(ASK_EVERY_S)
        with _transaction() as conn:
            _, asked, opened = _counts(conn, key_id, reader, since)
        if asked == opened:
            return True
    return False


def _remove_retired_files(folder: Path, reader: str) -> None:
    """Also of an earlier rotation whose service did not answer in time."""
    with _transaction() as conn:
        names = conn.scalars(
            text("""
            SELECT name FROM vault_keys k WHERE reader = :r AND retired_at IS NOT NULL
              AND NOT EXISTS (SELECT FROM vault_sealed v WHERE v.key_id = k.id)
            """),
            {"r": reader},
        ).all()
    for name in names:
        (folder / f"{name}.key").unlink(missing_ok=True)


def new(root: Path, reader: str) -> int:
    """EC-12: the old key is lost, and with it every value that was sealed for it."""
    folder = _folder(root, reader)
    with _new_file(folder) as key, _transaction() as conn:
        conn.execute(text("LOCK TABLE vault_sealed IN SHARE ROW EXCLUSIVE MODE"))
        old = _current(conn, reader)
        if old is None:
            raise Refusal(f"{reader} has no key yet: run create")
        if read_key(folder / f"{old.name}.key") is not None:
            raise Refusal(f"the key {old.name} is there and usable: run rotate, which keeps values")
        conn.execute(
            text("UPDATE vault_keys SET retired_at = now() WHERE id = :id"), {"id": old.id}
        )
        conn.execute(
            text("""
            DELETE FROM vault_sealed WHERE key_id IN (SELECT id FROM vault_keys WHERE reader = :r)
            """),
            {"r": reader},
        )
        # Nobody can report on a value that is not there, so this says it (contract C3).
        lost = conn.execute(
            text("""
            INSERT INTO vault_checks (secret_id, reader, opens, checked_at)
            SELECT id, :r, false, now() FROM vault_secrets
            WHERE kind = ANY(:kinds) AND ended_at IS NULL
              AND (valid_until IS NULL OR valid_until > now())
            ON CONFLICT (secret_id, reader) DO UPDATE SET opens = false, checked_at = now()
            """),
            {"r": reader, "kinds": KINDS[reader]},
        ).rowcount
        _register(conn, reader, key.public_key, "vault_key.renewed")
    _remove_retired_files(folder, reader)
    print(
        f"{reader}: the key is now {name_of(bytes(key.public_key))}; {lost} secrets must be entered"
        " again in the panel"
    )
    return 0


def main(argv: Sequence[str] | None = None, root: Path = ROOT) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("create", "status"):
        commands.add_parser(name, allow_abbrev=False)
    for name in ("rotate", "new"):
        commands.add_parser(name, allow_abbrev=False).add_argument("reader", choices=READERS)
    args = parser.parse_args(argv)
    try:
        if args.command == "create":
            return create(root)
        if args.command == "status":
            return status(root)
        return rotate(root, args.reader) if args.command == "rotate" else new(root, args.reader)
    except Refusal as exc:
        print(f"vault-keys: {exc}", file=sys.stderr)
    except (SQLAlchemyError, OSError) as exc:
        # A driver's text may hold a row.
        print(f"vault-keys: failed ({type(exc).__name__}); nothing changed", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
