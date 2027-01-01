"""CM-M2 T1573: scripts/prod/sudo/06-panel-uploads.sh, against a copy of the installed file (F156,
D-CM-61). nginx, systemctl and curl are small stand-ins here. The location itself was tried with
nginx 1.24 and the real panel (specs/023 research.md §10.3)."""

from __future__ import annotations

import os
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
SOURCE = ROOT / "infra/nginx/ai-control.injazedu.co.conf"
ZONES = ROOT / "infra/nginx/injazedu-ai-limits.conf"
OPENS = '    location ~ "^/livewire-[0-9a-f]{8}/upload-file$" {'
NEXT = "    location / {\n"
# What certbot added on the server: TLS lines in ours, and a second server that only redirects.
TLS = """
    listen [::]:443 ssl; # managed by Certbot
    listen 443 ssl; # managed by Certbot
    ssl_certificate /etc/letsencrypt/live/ai-control.injazedu.co/fullchain.pem; # managed by Certbot
"""
REDIRECT = """
server {
    if ($host = ai-control.injazedu.co) {
        return 301 https://$host$request_uri;
    } # managed by Certbot

    listen 80;
    server_name ai-control.injazedu.co;
    return 404; # managed by Certbot
}
"""
STAND_INS = {
    "id": "echo 0",
    "sleep": "true",
    "nginx": 'echo "nginx $*" >> "$LOG"; [ ! -e "$FAILS/nginx" ]',
    "systemctl": 'echo "systemctl $*" >> "$LOG"',
    # As nginx would answer with what the file says now.
    "curl": """
        cat > "$FAILS/sent"; [ "$(wc -c < "$FAILS/sent")" -gt 2097152 ] || exit 9
        address="${@: -1}"; path="${address#https://ai-control.injazedu.co}"
        [ "$path" != "$address" ] || exit 9
        echo "curl $path" >> "$LOG"
        [ ! -e "$FAILS/panel" ] || { printf 502; exit; }
        case "$path" in
          /livewire-00000000/upload-file)
            grep -q 'client_max_body_size 101m;' "$NGINX_ETC"/sites-available/ai-control* \
              && printf 404 || printf 413 ;;
          *) [ -e "$FAILS/open" ] && printf 404 || printf 413 ;;
        esac
    """,
}
ASKS = ["curl /livewire-00000000/upload-file", "curl /livewire-00000000/update"]


def _block() -> str:
    """The location with its comment and the empty line after it."""
    found = re.search(
        r"(    #[^\n]*\n)+" + re.escape(OPENS) + r"\n.*?\n    }\n\n", SOURCE.read_text(), re.S
    )
    assert found
    return found[0]


@dataclass
class Server:
    folder: Path

    def __post_init__(self) -> None:
        self.site = self.folder / "nginx/sites-available/ai-control.injazedu.co"
        self.other = self.folder / "nginx/sites-available/ai.injazedu.co"
        self.site.parent.mkdir(parents=True)
        installed = SOURCE.read_text().replace(_block(), "")
        self.before = installed.replace("    listen 80;\n    listen [::]:80;\n", TLS) + REDIRECT
        self.site.write_text(self.before)
        self.zones = self.folder / "nginx/conf.d/injazedu-ai-limits.conf"
        self.zones.parent.mkdir()
        # What 02-nginx-certbot.sh put there in October.
        self.zones_before = ZONES.read_text().partition("# CM-M2")[0]
        self.zones.write_text(self.zones_before)
        self.other.write_text(NEXT)
        self.other.chmod(0)  # Opening it would fail.
        (self.folder / "bin").mkdir()
        (self.folder / "fails").mkdir()
        for name, body in STAND_INS.items():
            (self.folder / "bin" / name).write_text(f"#!/usr/bin/env bash\n{body}\n")
            (self.folder / "bin" / name).chmod(0o755)
        self.environment = {
            "PATH": f"{self.folder / 'bin'}:{os.environ['PATH']}",
            "NGINX_ETC": str(self.folder / "nginx"),
            "NGINX_BACKUPS": str(self.folder / "backups"),
            "LOG": str(self.folder / "log"), "FAILS": str(self.folder / "fails"),
        }  # fmt: skip

    def run(self) -> subprocess.CompletedProcess[str]:
        (self.folder / "log").write_text("")
        return subprocess.run(
            ["bash", str(ROOT / "scripts/prod/sudo/06-panel-uploads.sh")],
            capture_output=True, text=True, timeout=30, env=self.environment,
        )  # fmt: skip

    def log(self) -> list[str]:
        return (self.folder / "log").read_text().splitlines()

    def copies(self) -> list[Path]:
        return sorted((self.folder / "backups").glob("*"))

    def untouched(self) -> bool:
        return (self.site.read_text(), self.zones.read_text()) == (self.before, self.zones_before)


@pytest.fixture
def server(tmp_path: Path) -> Server:
    return Server(tmp_path)


def test_one_location_is_added_and_a_second_run_changes_nothing(server: Server) -> None:
    server.site.chmod(0o640)
    done = server.run()
    assert done.returncode == 0, done.stderr
    # Exactly the repository's own location, in its place there, and not a character more.
    assert server.site.read_text() == server.before.replace(NEXT, _block() + NEXT)
    assert server.site.stat().st_mode & 0o777 == 0o640
    assert server.zones.read_text() == ZONES.read_text() != server.zones_before
    assert server.log() == ["nginx -t", "systemctl reload nginx", *ASKS]
    (copy,) = server.copies()
    assert (copy / "panel").read_text() == server.before
    assert (copy / "limits").read_text() == server.zones_before

    again = server.run()
    assert again.returncode == 0 and "nothing changed" in again.stdout
    assert server.log() == ASKS and server.copies() == [copy]


def test_only_one_address_is_opened(server: Server) -> None:
    server.run()
    text = server.site.read_text()
    assert re.findall(r"client_max_body_size (\w+);", text) == ["2m", "101m"]
    assert text.count("location ") == server.before.count("location ") + 1
    path = re.compile(OPENS.split('"')[1])
    assert path.match("/livewire-0a1b2c3d/upload-file")
    for other in (
        "/livewire-0a1b2c3d/update", "/livewire-0a1b2c3d/upload-file/", "/admin/upload-file",
        "/livewire/upload-file", "/x/livewire-0a1b2c3d/upload-file",
        "/livewire-0a1b2c3d/preview-file",
    ):  # fmt: skip
        assert not path.match(other), other


def test_the_way_back_that_it_prints_works(server: Server) -> None:
    printed = server.run().stdout.splitlines()[-1]
    command = printed.removeprefix("To undo it: sudo ")
    subprocess.run(["bash", "-c", command], check=True, env=server.environment, timeout=30)
    assert server.untouched()


@pytest.mark.parametrize(
    "change",
    [
        lambda text: text.replace(NEXT, NEXT.replace("/ {", "/  {")),
        lambda text: text + NEXT,
        lambda text: text.replace("    client_max_body_size 2m;\n", ""),
        lambda text: text + "    location = /livewire/upload-file {\n",
        lambda text: text + f"{OPENS}\n{OPENS}\n",
    ],
    ids=["another line", "two places", "another limit", "an upload already", "twice"],
)
def test_a_file_that_is_different_is_not_touched(
    server: Server, change: Callable[[str], str]
) -> None:
    server.before = change(server.before)
    server.site.write_text(server.before)
    refused = server.run()
    assert refused.returncode == 1 and "Nothing was changed" in refused.stderr
    assert server.untouched() and server.log() == [] and server.copies() == []


def test_zones_that_somebody_added_are_not_lost(server: Server) -> None:
    server.zones_before += "limit_req_zone $server_name zone=theirs:1m rate=1r/s;\n"
    server.zones.write_text(server.zones_before)
    refused = server.run()
    assert refused.returncode == 1 and "Nothing was changed" in refused.stderr
    assert server.untouched() and server.log() == [] and server.copies() == []


def test_the_location_names_zones_that_exist() -> None:
    named = set(re.findall(r"limit_conn (\w+) \d+;", _block()))
    assert named == set(re.findall(r"limit_conn_zone \S+ zone=(\w+):", ZONES.read_text()))
    assert len(named) == 2


def test_a_missing_file(server: Server) -> None:
    server.site.unlink()
    assert server.run().returncode == 1
    assert not server.site.exists() and server.log() == []


def test_nginx_refuses_the_file(server: Server) -> None:
    (server.folder / "fails/nginx").touch()
    failed = server.run()
    assert failed.returncode == 1 and "nothing was reloaded" in failed.stderr
    assert server.untouched() and server.log() == ["nginx -t"]


@pytest.mark.parametrize(
    ("fault", "asked"), [("panel", ASKS[:1]), ("open", ASKS)], ids=["no panel", "all open"]
)
def test_the_limits_are_not_as_they_should_be(server: Server, fault: str, asked: list[str]) -> None:
    (server.folder / "fails" / fault).touch()
    failed = server.run()
    assert failed.returncode == 1 and "as before" in failed.stderr
    assert server.untouched()
    reload = ["nginx -t", "systemctl reload nginx"]
    assert server.log() == [*reload, *asked, *reload]
