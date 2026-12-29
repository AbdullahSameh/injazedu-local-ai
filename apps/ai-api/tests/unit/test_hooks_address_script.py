"""PF-M4b T1461: scripts/prod/sudo/05-hooks-address.sh, against copies of the installed files
(FR-1442, F118; specs/022 contracts/webhook-addresses.md X8). nginx, systemctl and curl are small
stand-ins here."""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
OLD = "    location = /webhooks/whatsapp_cloud {"
NEW = '    location ~ "^/webhooks/whatsapp_cloud/[A-Za-z0-9]{32}$" {'
OLD_SHARED = "map $uri $injazedu_ai_hooks_path {}\n"
# What certbot added on the server.
CERTBOT = """
    listen [::]:443 ssl; # managed by Certbot
    listen 443 ssl; # managed by Certbot
    ssl_certificate /etc/letsencrypt/live/hooks.injazedu.co/fullchain.pem; # managed by Certbot
"""
STAND_INS = {
    "id": "echo 0",
    "sleep": "true",
    "nginx": 'echo "nginx $*" >> "$LOG"; [ ! -e "$FAILS/nginx" ]',
    "systemctl": 'echo "systemctl $*" >> "$LOG"',
    "curl": """
        [ "${@: -1}" != https://hooks.injazedu.co/webhooks/whatsapp_cloud/ ] || exit 9
        echo "curl" >> "$LOG"
        [ -e "$FAILS/curl" ] && printf '<html>404 Not Found</html>404' || printf 404
    """,
}


@dataclass
class Server:
    folder: Path

    def __post_init__(self) -> None:
        self.site = self.folder / "nginx/sites-available/hooks.injazedu.co"
        self.shared = self.folder / "nginx/conf.d/injazedu-ai-hooks.conf"
        self.other = self.folder / "nginx/sites-available/ai.injazedu.co"
        for file in (self.site, self.shared):
            file.parent.mkdir(parents=True)
        source = (ROOT / "infra/nginx/hooks.injazedu.co.conf").read_text()
        assert source.count(NEW) == 1
        self.before = source.replace(NEW, OLD).replace("server_tokens off;", CERTBOT)
        self.site.write_text(self.before)
        self.shared.write_text(OLD_SHARED)
        self.other.write_text(f"{OLD}\n")
        self.other.chmod(0)  # Opening it would fail.
        (self.folder / "bin").mkdir()
        (self.folder / "fails").mkdir()
        for name, body in STAND_INS.items():
            (self.folder / "bin" / name).write_text(f"#!/usr/bin/env bash\n{body}\n")
            (self.folder / "bin" / name).chmod(0o755)

    def run(self) -> subprocess.CompletedProcess[str]:
        (self.folder / "log").write_text("")
        return subprocess.run(
            ["bash", str(ROOT / "scripts/prod/sudo/05-hooks-address.sh")],
            capture_output=True, text=True, timeout=30,
            env={
                "PATH": f"{self.folder / 'bin'}:{os.environ['PATH']}",
                "NGINX_ETC": str(self.folder / "nginx"),
                "NGINX_BACKUPS": str(self.folder / "backups"),
                "LOG": str(self.folder / "log"), "FAILS": str(self.folder / "fails"),
            },
        )  # fmt: skip

    def log(self) -> list[str]:
        return (self.folder / "log").read_text().splitlines()

    def copies(self) -> list[Path]:
        return sorted((self.folder / "backups").glob("*")) if self.kept else []

    @property
    def kept(self) -> bool:
        return (self.folder / "backups").exists()

    def untouched(self) -> bool:
        return self.site.read_text() == self.before and self.shared.read_text() == OLD_SHARED


@pytest.fixture
def server(tmp_path: Path) -> Server:
    return Server(tmp_path)


def test_one_line_changes_and_a_second_run_changes_nothing(server: Server) -> None:
    server.site.chmod(0o640)
    done = server.run()
    assert done.returncode == 0, done.stderr
    assert server.site.read_text() == server.before.replace(OLD, NEW)
    assert server.site.stat().st_mode & 0o777 == 0o640
    assert server.shared.read_text() == (ROOT / "infra/nginx/injazedu-ai-hooks.conf").read_text()
    assert server.log() == ["nginx -t", "systemctl reload nginx", "curl"]
    (copy,) = server.copies()
    assert (copy / "site").read_text() == server.before
    assert (copy / "shared").read_text() == OLD_SHARED

    again = server.run()
    assert again.returncode == 0 and "nothing changed" in again.stdout
    assert server.log() == ["curl"]
    assert server.copies() == [copy]


def test_the_way_back_that_it_prints_works(server: Server) -> None:
    printed = server.run().stdout.splitlines()[-1]
    command = printed.removeprefix("To undo it: sudo ")
    environment = {"PATH": f"{server.folder / 'bin'}:{os.environ['PATH']}"}
    for name in ("LOG", "FAILS"):
        environment[name] = str(server.folder / name.lower())
    subprocess.run(["bash", "-c", command], check=True, env=environment, timeout=30)
    assert server.untouched()


@pytest.mark.parametrize(
    "change",
    [
        lambda text: text.replace(OLD, OLD.replace("= ", "=")),
        lambda text: text + f"{OLD}\n}}\n",
        lambda text: text + f"{NEW}\n}}\n",
    ],
    ids=["another line", "twice", "both"],
)
def test_a_file_that_is_different_is_not_touched(server: Server, change: object) -> None:
    server.before = change(server.before)  # type: ignore[operator]
    server.site.write_text(server.before)
    refused = server.run()
    assert refused.returncode == 1 and "Nothing was changed" in refused.stderr
    assert server.untouched() and server.log() == [] and not server.kept


def test_a_missing_file(server: Server) -> None:
    server.shared.unlink()
    assert server.run().returncode == 1
    assert server.site.read_text() == server.before and server.log() == []


def test_nginx_refuses_the_files(server: Server) -> None:
    (server.folder / "fails/nginx").touch()
    failed = server.run()
    assert failed.returncode == 1 and "nothing was reloaded" in failed.stderr
    assert server.untouched() and server.log() == ["nginx -t"]


def test_the_address_does_not_lead_to_the_service(server: Server) -> None:
    (server.folder / "fails/curl").touch()
    failed = server.run()
    assert failed.returncode == 1 and "as before" in failed.stderr
    assert server.untouched()
    assert server.log() == [
        "nginx -t", "systemctl reload nginx", "curl", "nginx -t", "systemctl reload nginx",
    ]  # fmt: skip
