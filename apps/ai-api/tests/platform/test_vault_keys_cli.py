"""PF-M4b T1413 and T1459 (FR-1422, SC-1407, A6; specs/022 contracts/vault.md K3–K6, R1–R5): the key
script. It commits, as it does on the server, and the tables are empty again afterwards."""

from __future__ import annotations

import os
import socket
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from app.infrastructure.vault import CannotOpen, KeyRing
from app.scripts import vault_keys
from nacl.public import PublicKey, SealedBox
from sqlalchemy import Engine, Row, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError

from tests.support.channel_rows import (
    add_address,
    add_app,
    add_secret,
    add_token,
    end_secret,
)

SECRET, FORMER, TOKEN, ACCESS = "app-secret-1", "app-secret-0", "verify-token-1", "access-token-1"
COMMANDS = (["create"], ["status"], ["rotate", "worker"], ["new", "worker"])
CLEAN = (
    "vault_checks", "vault_sealed", "vault_secrets", "vault_keys", "webhook_addresses",
    "channel_tokens", "meta_app_access", "meta_apps",
)  # fmt: skip


@pytest.fixture
def db(at_head: None, monkeypatch: pytest.MonkeyPatch) -> Iterator[Engine]:
    monkeypatch.setenv("MIGRATOR_DATABASE_URL", os.environ["TEST_DATABASE_URL"])
    monkeypatch.setattr(vault_keys, "REPORT_AFTER", timedelta(0))
    engine = create_engine(os.environ["TEST_DATABASE_URL"])
    try:
        _empty(engine)
        yield engine
    finally:
        _empty(engine)
        engine.dispose()


def _empty(engine: Engine) -> None:
    with engine.begin() as conn:
        for table in CLEAN:
            conn.execute(text(f"DELETE FROM {table}"))
        conn.execute(text("DELETE FROM audit_events WHERE action LIKE 'vault_key.%'"))


@pytest.fixture
def root(tmp_path: Path) -> Path:
    for reader in vault_keys.READERS:
        (tmp_path / reader).mkdir(mode=0o700)
    return tmp_path


def _keys(db: Engine, reader: str) -> list[Row[Any]]:
    with db.connect() as conn:
        return list(
            conn.execute(
                text("SELECT * FROM vault_keys WHERE reader = :r ORDER BY id"), {"r": reader}
            )
        )


def _files(root: Path) -> set[Path]:
    return {path.relative_to(root) for path in root.rglob("*") if path.is_file()}


def _open(db: Engine, root: Path, reader: str) -> dict[int, str]:
    """What the reader's service can open now, by secret."""
    ring, found = KeyRing(root / reader), {}
    with db.connect() as conn:
        for row in conn.execute(
            text("""
            SELECT v.secret_id, v.sealed, k.name FROM vault_sealed v
            JOIN vault_keys k ON k.id = v.key_id WHERE k.reader = :r
            """),
            {"r": reader},
        ):
            found[row.secret_id] = ring.open(row.name, bytes(row.sealed)).decode()
    return found



def _public(db: Engine, reader: str) -> Any:
    row = _keys(db, reader)[-1]

    class Key:
        name = row.name
        public = bytes(row.public_key)

        # As `TestKey.private` is read.
        private = SimpleNamespace(public_key=PublicKey(bytes(row.public_key)))

    Key.reader = reader  # type: ignore[attr-defined]
    return Key


@pytest.fixture
def filled(db: Engine, root: Path) -> dict[str, int]:
    """Both keys, and each kind of secret; the app secret has a former one."""
    assert vault_keys.main(["create"], root) == 0
    keys = {reader: _public(db, reader) for reader in vault_keys.READERS}
    with db.begin() as conn:
        app = add_app(conn, 1)
        address, _ = add_address(conn, app)
        former = add_secret(conn, "app_secret", FORMER, app=app, tenant=1, keys=keys)
        conn.execute(
            text("UPDATE vault_secrets SET valid_until = now() + interval '7 days' WHERE id = :s"),
            {"s": former},
        )
        return {
            "app": app,
            "former": former,
            "current": add_secret(conn, "app_secret", SECRET, app=app, tenant=1, keys=keys),
            "verify": add_secret(conn, "verify_token", TOKEN, address=address, tenant=1, keys=keys),
            "access": add_secret(
                conn, "access_token", ACCESS, token=add_token(conn, 1, app), tenant=1, keys=keys
            ),
        }


def _service(db: Engine, root: Path, reader: str) -> Callable[[float], None]:
    """What happens while the script waits: the reader's service reports."""

    def report(_: float) -> None:
        ring = KeyRing(root / reader)
        with db.begin() as conn:
            for row in conn.execute(
                text("""
                SELECT v.secret_id, v.sealed, k.name FROM vault_sealed v
                JOIN vault_keys k ON k.id = v.key_id WHERE k.reader = :r
                """),
                {"r": reader},
            ).all():
                try:
                    opens = bool(ring.open(row.name, bytes(row.sealed)))
                except CannotOpen:
                    opens = False
                conn.execute(
                    text("""
                    INSERT INTO vault_checks VALUES (:s, :r, :o, clock_timestamp())
                    ON CONFLICT (secret_id, reader) DO UPDATE
                    SET opens = excluded.opens, checked_at = excluded.checked_at
                    """),
                    {"s": row.secret_id, "r": reader, "o": opens},
                )

    return report


def test_create_makes_one_pair_per_reader_and_twice_changes_nothing(
    db: Engine, root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert vault_keys.main(["status"], root) == 1
    assert "no key yet" in capsys.readouterr().out
    assert vault_keys.main(["create"], root) == 0
    files = _files(root)
    keys = {reader: _keys(db, reader) for reader in vault_keys.READERS}
    assert files == {Path(reader, f"{rows[0].name}.key") for reader, rows in keys.items()}
    assert all((root / file).stat().st_mode & 0o777 == 0o600 for file in files)
    assert all((root / reader).stat().st_mode & 0o777 == 0o700 for reader in keys)
    for reader, (row,) in keys.items():
        assert row.retired_at is None
        ring = KeyRing(root / reader)
        assert ring.open(row.name, SealedBox(PublicKey(row.public_key)).encrypt(b"x")) == b"x"

    assert vault_keys.main(["create"], root) == 0
    assert _files(root) == files
    assert vault_keys.main(["status"], root) == 0  # Nothing is sealed yet, so nothing is wrong.
    with db.connect() as conn:
        events = conn.execute(
            text("""
            SELECT tenant_id, actor_user_id, actor_kind, action, subject_type, metadata
            FROM audit_events WHERE action LIKE 'vault_key.%' ORDER BY id
            """)
        ).all()
    assert [tuple(event) for event in events] == [
        (None, None, "system", "vault_key.created", "vault_key", {"reader": reader})
        for reader in vault_keys.READERS
    ]
    out, err = capsys.readouterr()
    for file in files:
        private = (root / file).read_text()
        assert private not in out + err and private[:12] not in out + err


def test_status_says_what_does_not_fit(
    db: Engine, root: Path, filled: dict[str, int], capsys: pytest.CaptureFixture[str]
) -> None:
    assert vault_keys.main(["status"], root) == 1
    assert (
        "3 values are sealed for it, its service looks at 3, and said in the last 5 minutes that it"
        " opens 0"
    ) in capsys.readouterr().out
    for reader in vault_keys.READERS:
        _service(db, root, reader)(0)
    assert vault_keys.main(["status"], root) == 0
    (root / "worker" / f"{_keys(db, 'worker')[0].name}.key").unlink()
    capsys.readouterr()
    assert vault_keys.main(["status"], root) == 1
    assert "MISSING" in capsys.readouterr().out


@pytest.mark.parametrize("command", COMMANDS)
def test_a_folder_that_others_can_read_is_refused(
    db: Engine, root: Path, command: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    (root / "worker").chmod(0o750)
    assert vault_keys.main(command, root) == 1
    assert "mode 700" in capsys.readouterr().err
    assert _files(root) == set() and _keys(db, "worker") == []
    (root / "worker").rmdir()
    assert vault_keys.main(command, root) == 1
    assert "run prepare" in capsys.readouterr().err


def test_a_database_before_0021_is_refused(
    root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The maintenance database of the same server has none of our tables."""
    url = make_url(os.environ["TEST_DATABASE_URL"]).set(database="postgres")
    monkeypatch.setenv("MIGRATOR_DATABASE_URL", url.render_as_string(hide_password=False))
    assert vault_keys.main(["create"], root) == 1
    assert "older than 0021" in capsys.readouterr().err
    assert _files(root) == set()


@pytest.mark.parametrize("reader", vault_keys.READERS)
def test_a_rotation_keeps_every_value_that_counts(
    db: Engine, root: Path, filled: dict[str, int], reader: str
) -> None:
    before = _open(db, root, reader)
    assert set(before.values()) >= {SECRET, FORMER}
    (old,) = _keys(db, reader)
    other = _open(db, root, "worker" if reader == "ingress" else "ingress")
    # What is over is not sealed again (R5), though its value is still there.
    with db.begin() as conn:
        end_secret(conn, filled["former"], "expired")
    before.pop(filled["former"])

    assert vault_keys.rotate(root, reader, _service(db, root, reader)) == 0

    was, now = _keys(db, reader)
    assert was.id == old.id and was.retired_at is not None and now.retired_at is None
    assert _open(db, root, reader) == before
    assert {file.name for file in _files(root) if file.parts[0] == reader} == {f"{now.name}.key"}
    assert _open(db, root, "worker" if reader == "ingress" else "ingress") == other
    with db.connect() as conn:
        assert conn.scalar(
            text("SELECT count(*) FROM audit_events WHERE action = 'vault_key.rotated'")
        ) == 1  # fmt: skip


def test_a_service_that_does_not_answer_keeps_the_old_file(
    db: Engine, root: Path, filled: dict[str, int], capsys: pytest.CaptureFixture[str]
) -> None:
    waited: list[float] = []
    assert vault_keys.rotate(root, "ingress", waited.append) == 1
    assert sum(waited) == vault_keys.WAIT_S
    old, now = _keys(db, "ingress")
    names = {file.stem for file in _files(root) if file.parts[0] == "ingress"}
    assert names == {old.name, now.name}
    assert "stays" in capsys.readouterr().out
    # Everything can be opened all the same, and the next rotation removes both old files.
    assert set(_open(db, root, "ingress").values()) == {SECRET, FORMER, TOKEN}
    assert vault_keys.rotate(root, "ingress", _service(db, root, "ingress")) == 0
    names = {file.stem for file in _files(root) if file.parts[0] == "ingress"}
    assert names == {_keys(db, "ingress")[-1].name}


@pytest.mark.parametrize("off", ["webhook_addresses", "meta_apps"])
def test_what_the_public_service_does_not_look_at_is_not_waited_for(
    db: Engine,
    root: Path,
    filled: dict[str, int],
    capsys: pytest.CaptureFixture[str],
    off: str,
) -> None:
    """R3, C3: an app or address that is off. Its values are sealed for the new key all the same."""
    with db.begin() as conn:
        conn.execute(text(f"UPDATE {off} SET enabled = false"))
    waited: list[float] = []
    assert vault_keys.rotate(root, "ingress", waited.append) == 0
    assert waited == []
    assert set(_open(db, root, "ingress").values()) == {SECRET, FORMER, TOKEN}
    capsys.readouterr()
    _service(db, root, "worker")(0)
    assert vault_keys.main(["status"], root) == 0
    assert "3 values are sealed for it, its service looks at 0," in capsys.readouterr().out
    assert vault_keys.rotate(root, "worker", waited.append) == 1  # The worker looks at all of its.


def test_a_report_about_the_old_values_does_not_count(
    db: Engine, root: Path, filled: dict[str, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The public service may use a list from before the rotation for 30 seconds."""
    monkeypatch.setattr(vault_keys, "REPORT_AFTER", timedelta(hours=1))
    assert vault_keys.rotate(root, "ingress", _service(db, root, "ingress")) == 1


def test_an_error_in_the_middle_changes_nothing(
    db: Engine, root: Path, filled: dict[str, int], capsys: pytest.CaptureFixture[str]
) -> None:
    with db.begin() as conn:
        conn.execute(
            text("UPDATE vault_sealed SET sealed = :v WHERE secret_id = :s"),
            {"v": os.urandom(80), "s": filled["access"]},
        )
        before = conn.execute(text("SELECT * FROM vault_sealed ORDER BY 1, 2")).all()
    files = _files(root)
    assert vault_keys.main(["rotate", "worker"], root) == 1
    out, err = capsys.readouterr()
    assert f"the secret {filled['access']} cannot be opened" in err and not out
    assert _files(root) == files and len(_keys(db, "worker")) == 1
    with db.connect() as conn:
        assert conn.execute(text("SELECT * FROM vault_sealed ORDER BY 1, 2")).all() == before


@pytest.mark.parametrize("command", ["rotate", "new"])
def test_a_lost_answer_to_the_commit_keeps_the_new_key(
    db: Engine, root: Path, filled: dict[str, int], command: str,
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    """R2 (review R8): the database has the new key, and its values are sealed for it alone."""
    real = vault_keys._transaction
    calls = 0

    @contextmanager
    def lost() -> Iterator[Any]:
        nonlocal calls
        calls += 1
        with real() as conn:
            yield conn
        if calls == 1:
            raise OSError("the connection was lost")

    if command == "new":
        (old,) = (root / "worker").iterdir()
        old.unlink()
    monkeypatch.setattr(vault_keys, "_transaction", lost)
    assert vault_keys.main([command, "worker"], root) == 1
    name = _keys(db, "worker")[-1].name
    assert (root / "worker" / f"{name}.key").exists()
    said = capsys.readouterr().err
    assert f"the key {name} is in use: its file stays" in said and "nothing changed" not in said
    if command == "rotate":
        assert set(_open(db, root, "worker").values()) >= {SECRET, ACCESS}


def test_the_connection_breaks_while_the_commit_is_finished(
    db: Engine, root: Path, filled: dict[str, int],
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    """R2 (review N7): the server still works on it, so its answer now would be "no such key". The
    question waits for it."""
    real, calls = vault_keys._transaction, 0

    @contextmanager
    def breaks() -> Iterator[Any]:
        nonlocal calls
        calls += 1
        first = calls == 1
        with real() as conn:
            yield conn
            if first:
                line = os.dup(conn.connection.driver_connection.pgconn.socket)
                cut = lambda: socket.socket(fileno=line).shutdown(socket.SHUT_RDWR)  # noqa: E731
                threading.Timer(0.5, cut).start()

    with db.begin() as conn:  # A slow disk.
        conn.execute(text("""
            CREATE FUNCTION slow_commit() RETURNS trigger LANGUAGE plpgsql
            AS $$ BEGIN PERFORM pg_sleep(1.5); RETURN NULL; END $$"""))
        conn.execute(text("""
            CREATE CONSTRAINT TRIGGER slow_commit AFTER INSERT ON vault_keys
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION slow_commit()"""))
    try:
        monkeypatch.setattr(vault_keys, "_transaction", breaks)
        assert vault_keys.main(["rotate", "worker"], root) == 1
    finally:
        with db.begin() as conn:  # It waits for a commit that is not finished.
            conn.execute(text("DROP TRIGGER slow_commit ON vault_keys"))
            conn.execute(text("DROP FUNCTION slow_commit()"))
    name = _keys(db, "worker")[-1].name
    assert f"the key {name} is in use: its file stays" in capsys.readouterr().err
    assert set(_open(db, root, "worker").values()) >= {SECRET, ACCESS}


def test_a_file_stays_when_nobody_can_say(
    db: Engine, root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """R2: a file too many does no harm. One too few loses every value."""

    @contextmanager
    def gone() -> Iterator[Any]:
        raise OSError
        yield

    monkeypatch.setattr(vault_keys, "_transaction", gone)
    refused = pytest.raises(vault_keys.Refusal, match="may be in use")
    with refused, vault_keys._new_file(root / "worker"):
        raise OSError
    assert len(_files(root)) == 1


def test_a_secret_saved_meanwhile_waits_and_is_refused(
    db: Engine, root: Path, filled: dict[str, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Research F113: the panel then reads the keys again and seals once more (contract S3)."""
    old_key, refused, waiting = _public(db, "worker"), [], threading.Event()

    def save() -> None:
        waiting.set()
        try:
            with db.begin() as conn:
                add_secret(
                    conn, "access_token", "new", token=add_token(conn, 1, filled["app"]), tenant=1,
                    keys={"worker": old_key},
                )  # fmt: skip
        except DBAPIError as exc:
            refused.append(str(exc.orig))

    person = threading.Thread(target=save)
    seal_again = vault_keys._seal_again

    def while_it_seals(*args: Any) -> int:
        person.start()
        waiting.wait()
        time.sleep(0.5)
        assert person.is_alive() and not refused  # It waits for the rotation.
        return seal_again(*args)

    monkeypatch.setattr(vault_keys, "_seal_again", while_it_seals)
    assert vault_keys.rotate(root, "worker", _service(db, root, "worker")) == 0
    person.join(10)
    assert len(refused) == 1 and "vault_key_retired" in refused[0]
    assert set(_open(db, root, "worker").values()) == {SECRET, FORMER, ACCESS}


def test_a_lost_key(
    db: Engine, root: Path, filled: dict[str, int], capsys: pytest.CaptureFixture[str]
) -> None:
    """EC-12: the values of that reader are gone, and the panel says so for each."""
    assert vault_keys.main(["new", "worker"], root) == 1
    assert "run rotate" in capsys.readouterr().err
    (root / "worker" / f"{_keys(db, 'worker')[0].name}.key").unlink()
    assert vault_keys.main(["rotate", "worker"], root) == 1
    assert "run new" in capsys.readouterr().err

    assert vault_keys.main(["new", "worker"], root) == 0
    assert "3 secrets must be entered again" in capsys.readouterr().out
    assert _open(db, root, "worker") == {}
    assert set(_open(db, root, "ingress").values()) == {SECRET, FORMER, TOKEN}
    with db.connect() as conn:
        checks = conn.execute(text("SELECT secret_id, reader, opens FROM vault_checks")).all()
    assert {tuple(row) for row in checks} == {
        (filled[name], "worker", False) for name in ("current", "former", "access")
    }
    old, now = _keys(db, "worker")
    assert old.retired_at is not None and (root / "worker" / f"{now.name}.key").is_file()
    # The new one works at once.
    assert KeyRing(root / "worker").open(
        now.name, SealedBox(PublicKey(now.public_key)).encrypt(b"x")
    ) == b"x"  # fmt: skip


def test_before_there_is_a_key(
    db: Engine, root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for command in ("rotate", "new"):
        assert vault_keys.main([command, "ingress"], root) == 1
        assert "run create" in capsys.readouterr().err
    assert _files(root) == set()


def test_a_database_that_does_not_answer(
    root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("MIGRATOR_DATABASE_URL", "postgresql+psycopg://u:planted@127.0.0.1:1/x_test")
    assert vault_keys.main(["create"], root) == 1
    out, err = capsys.readouterr()
    assert "planted" not in out + err and _files(root) == set()
