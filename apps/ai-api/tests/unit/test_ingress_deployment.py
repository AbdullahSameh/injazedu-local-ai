"""PF-M4a: how the public webhook service is deployed, read from the files that deploy it (FR-1308,
FR-1311, FR-1313, FR-1315, FR-1332; specs/021 contracts/ingress.md W5, S1, S4, X2–X6, N4).

`make check-ingress-logs` runs the same files with nginx and Postgres.
"""

from __future__ import annotations

import json
import os
import re
import stat
import subprocess
from pathlib import Path
from typing import Any

import pytest
from app import ingress_main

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


def test_the_service_has_no_more_than_it_needs(services: dict[str, Any]) -> None:
    ingress = services["ai-ingress"]
    assert list(ingress["environment"]) == ["DATABASE_URL"]
    assert "//ai_ingress:" in ingress["environment"]["DATABASE_URL"]
    assert ingress["user"] == "1000:1000"
    assert ingress["read_only"] is True
    assert ingress["cap_drop"] == ["ALL"]
    assert ingress["security_opt"] == ["no-new-privileges:true"]
    assert int(ingress["mem_limit"]) == 192 * 1024 * 1024
    assert list(ingress["depends_on"]) == ["postgres"]
    assert [port["host_ip"] for port in ingress["ports"]] == ["127.0.0.1"]
    (mount,) = ingress["volumes"]
    assert (mount["target"], mount["read_only"]) == (str(ingress_main.SECRETS_DIR), True)
    assert mount["source"].endswith("secrets/ingress")
    if services["name"] == "production":
        # Next to the checkout, not in it, and it comes back by itself.
        assert Path(mount["source"]).parents[1] == ROOT.parent
        assert ingress["restart"] == "unless-stopped"
        assert ingress["logging"]["options"]["max-size"] == "10m"


def test_postgres_and_the_others_do_not_know_the_new_login(services: dict[str, Any]) -> None:
    """FR-1332: a new setting would make Docker recreate the database's container."""
    for name, service in services.items():
        if name not in ("name", "ai-ingress"):
            told = json.dumps(service)
            for word in ("ai_ingress", "CHANGE_ME_INGRESS", "AI_INGRESS", "secrets/ingress"):
                assert word not in told, name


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
    path = "/webhooks/whatsapp_cloud"
    assert re.findall(r"location ([^{]+) \{", site) == [f"= {path}", "/"]
    assert set(path.rsplit("/")[-1:]) == set(ingress_main.CHANNELS)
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


# --- scripts/prod/set-secret.sh ---

VALUE = "planted-secret-value"


def _set(folder: Path, *arguments: str, value: str = VALUE) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(ROOT / "scripts/prod/set-secret.sh"), *arguments],
        input=value, capture_output=True, text=True, timeout=30,
        env={"PATH": os.environ["PATH"], "INGRESS_SECRETS_ROOT": str(folder)},
    )  # fmt: skip


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    for reader in ("ingress", "sender"):
        (tmp_path / reader).mkdir()
    return tmp_path


def test_a_secret_is_stored_and_not_shown(folder: Path) -> None:
    first = _set(folder, "whatsapp_cloud", "app_secret", value=f"  {VALUE}\r\n")
    assert first.returncode == 0, first.stderr
    stored = folder / "ingress/whatsapp_cloud/app_secret"
    assert stored.read_text() == VALUE
    assert stat.S_IMODE(stored.stat().st_mode) == 0o600
    assert stat.S_IMODE(stored.parent.stat().st_mode) == 0o700
    assert "still closed" in first.stdout
    second = _set(folder, "whatsapp_cloud", "verify_token")
    assert "is OPEN" in second.stdout
    third = _set(folder, "whatsapp_cloud", "access_token", value="another")
    assert (folder / "sender/whatsapp_cloud/access_token").read_text() == "another"
    for run in (first, second, third):
        assert VALUE not in run.stdout + run.stderr and "another" not in run.stdout
    assert sorted(p.name for p in stored.parent.iterdir()) == ["app_secret", "verify_token"]


@pytest.mark.parametrize(
    ("arguments", "value"),
    [
        ((), VALUE), (("whatsapp_cloud",), VALUE), (("messenger", "app_secret"), VALUE),
        (("whatsapp_cloud", "../x"), VALUE), (("whatsapp_cloud", "app_secret", VALUE), VALUE),
        (("whatsapp_cloud", "app_secret"), " \n"),
    ],
)  # fmt: skip
def test_what_it_refuses(folder: Path, arguments: tuple[str, ...], value: str) -> None:
    run = _set(folder, *arguments, value=value)
    assert run.returncode != 0
    assert [p for p in folder.rglob("*") if p.is_file()] == []


def test_an_empty_answer_keeps_the_old_secret(folder: Path) -> None:
    _set(folder, "whatsapp_cloud", "app_secret")
    assert _set(folder, "whatsapp_cloud", "app_secret", value="\n").returncode == 1
    assert (folder / "ingress/whatsapp_cloud/app_secret").read_text() == VALUE
