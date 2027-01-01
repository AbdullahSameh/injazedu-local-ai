"""PF-M4a: how the public webhook service is deployed, read from the files that deploy it (FR-1308,
FR-1311, FR-1313, FR-1315, FR-1332; specs/021 contracts/ingress.md W5, S1, S4, X2–X6, N4).

`make check-ingress-logs` runs the same files with nginx and Postgres.

Amended by PF-M4b (2026-12-28): each key folder is in one service only, the address has a key, and
`set-secret.sh` is gone: secrets are entered in the panel (specs/022 contracts/vault.md K2,
contracts/webhook-addresses.md X2, X4).

Amended by CM-M2 (2026-12-30, D-CM-54): `ai-media` has the worker's key too, and is the only service
that writes customers' files.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest
from app import ingress_main
from app.infrastructure import vault

ROOT = Path(__file__).resolve().parents[4]
SITE = (ROOT / "infra/nginx/hooks.injazedu.co.conf").read_text()
SHARED = (ROOT / "infra/nginx/injazedu-ai-hooks.conf").read_text()
BASE = ["infra/docker-compose.yml"]
FILES = {"development": BASE, "production": [*BASE, "infra/docker-compose.prod.yml"]}


def _directives(source: str) -> str:
    return "\n".join(line.split("#")[0] for line in source.splitlines())


@pytest.fixture(scope="module", params=FILES)
def services(request: pytest.FixtureRequest) -> dict[str, Any]:
    files = [part for name in FILES[request.param] for part in ("-f", name)]
    environment = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME")}
    out = subprocess.run(
        ["docker", "compose", *files, "--env-file", ".env.production.example", "config",
         "--format", "json"],
        cwd=ROOT, env=environment, capture_output=True, text=True, check=True, timeout=60,
    )  # fmt: skip
    return {"name": request.param, **json.loads(out.stdout)["services"]}


def _each(services: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    return [(name, service) for name, service in services.items() if name != "name"]


def test_the_service_has_no_more_than_it_needs(services: dict[str, Any]) -> None:
    ingress = services["ai-ingress"]
    # Three settings of the C library, no secrets: large blocks go back to the system (022 §8.4).
    malloc = {name for name in ingress["environment"] if name.startswith("MALLOC_")}
    assert set(ingress["environment"]) - malloc == {"DATABASE_URL"}
    assert malloc == {"MALLOC_MMAP_THRESHOLD_", "MALLOC_TRIM_THRESHOLD_", "MALLOC_ARENA_MAX"}
    assert "//ai_ingress:" in ingress["environment"]["DATABASE_URL"]
    assert ingress["user"] == "1000:1000"
    assert ingress["read_only"] is True
    assert ingress["cap_drop"] == ["ALL"]
    assert ingress["security_opt"] == ["no-new-privileges:true"]
    assert int(ingress["mem_limit"]) == 192 * 1024 * 1024
    assert list(ingress["depends_on"]) == ["postgres"]
    assert [port["host_ip"] for port in ingress["ports"]] == ["127.0.0.1"]
    (mount,) = ingress["volumes"]
    assert (mount["target"], mount["read_only"]) == (str(vault.FOLDER), True)
    assert mount["source"].endswith("secrets/vault/ingress")
    if services["name"] == "production":
        # Next to the checkout, not in it, and it comes back by itself.
        assert Path(mount["source"]).parents[2] == ROOT.parent
        assert ingress["restart"] == "unless-stopped"
        assert ingress["logging"]["options"]["max-size"] == "10m"


def test_postgres_and_the_others_do_not_know_the_new_login(services: dict[str, Any]) -> None:
    """FR-1332: a new setting would make Docker recreate the database's container."""
    for name, service in services.items():
        if name not in ("name", "ai-ingress"):
            told = json.dumps(service)
            for word in ("ai_ingress", "CHANGE_ME_INGRESS", "AI_INGRESS", "vault/ingress"):
                assert word not in told, name


def test_the_workers_key_is_in_two_services(services: dict[str, Any]) -> None:
    """022 K2, N2: neither the panel nor the classifier, which runs the same code, has a key."""
    production = services["name"] == "production"
    holders = {}
    for name, service in _each(services):
        for mount in service.get("volumes", []):
            if mount["target"] == str(vault.FOLDER):
                holders[name] = mount
    assert set(holders) == {"ai-ingress", "ai-worker", "ai-media"}
    for name in ("ai-worker", "ai-media"):
        mount = holders[name]
        assert mount["source"].endswith("secrets/vault/worker") and mount["read_only"] is True
        if production:
            assert Path(mount["source"]).parents[2] == ROOT.parent
    assert "/vault" not in json.dumps(services["ai-control"])
    address = services["ai-control"]["environment"]["WEBHOOK_BASE_URL"]
    assert address == "https://hooks.injazedu.co"


def test_files_have_a_service_of_their_own(services: dict[str, Any]) -> None:
    """CM-M2 (023 data-model §10, D-CM-54): files wait for nobody, and nobody waits for them."""
    production = services["name"] == "production"
    media = services["ai-media"]
    assert media["command"] == [
        "dramatiq", "app.workers.main", "--processes", "1", "--threads", "6",
        "--queues", "channel_media",
    ]  # fmt: skip
    assert int(media["mem_limit"]) == 384 * 1024 * 1024
    assert "ports" not in media
    assert set(media["environment"]) == {
        "DATABASE_URL", "REDIS_URL", "LOG_LEVEL", "WORKER_HEARTBEAT_INTERVAL_S",
        "WORKER_HEARTBEAT_TTL_S",
    }  # fmt: skip
    if production:
        assert media["restart"] == "unless-stopped"
        assert media["logging"]["options"]["max-size"] == "10m"
    # Who may see the files, and who may write them.
    seen = {
        (name, mount["target"], mount.get("read_only", False))
        for name, service in _each(services)
        for mount in service.get("volumes", [])
        if mount["target"] in ("/media", "/uploads")
    }
    assert seen == {
        ("ai-media", "/media", False), ("ai-media", "/uploads", False),
        ("ai-control", "/media", True), ("ai-control", "/uploads", False),
    }  # fmt: skip
    # Its queue has one reader.
    readers = [name for name, service in _each(services)
               if "channel_media" in (service.get("command") or [])]  # fmt: skip
    assert readers == ["ai-media"]


@pytest.mark.parametrize("image", ["ai-api/Dockerfile", "ai-control/Dockerfile"])
def test_the_folder_for_uploads_belongs_to_the_panels_user(image: str) -> None:
    """A new volume takes its owner from the image that is started first, so both say the same."""
    assert "install -d -o 10001 -g 10001 -m 0750 /uploads" in (ROOT / "apps" / image).read_text()
    released = (ROOT / "apps/ai-control/Dockerfile.prod").read_text()
    assert "useradd --uid 10001 --user-group" in released
    assert "install -d -o panel -g panel -m 0750 /uploads" in released


def test_the_limits_of_the_service() -> None:
    assert ingress_main.MAX_AT_ONCE == 20
    source = Path(ingress_main.__file__).read_text()
    for setting in (
        "limit_concurrency=MAX_AT_ONCE", "access_log=False", "server_header=False",
        "log_config=None", "timeout_graceful_shutdown=5",
    ):  # fmt: skip
        assert setting in source


def test_nginx_forwards_one_path_and_logs_nothing_a_caller_wrote() -> None:
    site, shared = _directives(SITE), _directives(SHARED)
    pattern = "^/webhooks/whatsapp_cloud/[A-Za-z0-9]{32}$"
    assert re.findall(r"location (.+) \{\n", site) == [f'~ "{pattern}"', "/"]
    assert pattern.split("/")[2:3] == list(ingress_main.CHANNELS)
    # What the log says of it has no key (022 X4).
    assert f'"~{pattern}" /webhooks/whatsapp_cloud;' in shared
    assert site.count("proxy_pass") == 1
    assert "limit_except GET POST" in site
    assert "client_max_body_size 4m;" in site
    assert "error_log /dev/null crit;" in site and "error_log" not in shared
    assert re.findall(r"access_log (.*);", site) == [
        "/var/log/nginx/injazedu-ai-hooks.log injazedu_ai_hooks"
    ]
    log_format = shared[shared.index("log_format") :]
    assert set(re.findall(r"\$(\w+)", log_format)) == {
        "time_iso8601", "remote_addr", "request_method", "injazedu_ai_hooks_path", "status",
        "request_length", "request_time", "upstream_status", "upstream_response_time",
    }  # fmt: skip
    assert "return 301 https://hooks.injazedu.co/;" in site
    # Nothing repeats an address back, where the query would go with it.
    assert not re.search(r"\$(request|request_uri|args|query_string|uri|arg_\w+)\b", site)


def test_certbot_leaves_the_redirect_to_the_file() -> None:
    script = (ROOT / "scripts/prod/sudo/02-nginx-certbot.sh").read_text()
    assert '[ "$d" != hooks.injazedu.co ] || options=(--no-redirect)' in script
    assert "ai-control.injazedu.co ai.injazedu.co hooks.injazedu.co" in script


def test_the_key_folders_exist_before_a_service_starts() -> None:
    """022 K4, T1466: Docker would make them for root, and no service could read them."""
    deploy = (ROOT / "scripts/prod/deploy.sh").read_text()
    before, after = deploy.split("scripts/prod/vault-keys.sh prepare")
    assert "git checkout" in before and '"$dc" up' not in before
    assert '"$dc" up -d --remove-orphans' in after


def test_preparing_the_folders_twice_changes_nothing(tmp_path: Path) -> None:
    vault_root = tmp_path / "secrets" / "vault"
    run = {"DC": "false", "VAULT_ROOT": str(vault_root), "PATH": os.environ["PATH"]}
    for said in (4, 0):
        done = subprocess.run(
            [ROOT / "scripts/vault_keys.sh", "prepare"], env=run, capture_output=True, text=True
        )
        assert (done.returncode, done.stdout.count("created")) == (0, said)
        for folder in (vault_root, vault_root / "ingress", vault_root / "worker"):
            assert folder.stat().st_mode & 0o777 == 0o700
        (vault_root / "worker" / "a.key").write_text("kept")
    assert (vault_root / "worker" / "a.key").read_text() == "kept"
