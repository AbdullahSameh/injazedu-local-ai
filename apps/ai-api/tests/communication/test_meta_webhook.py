"""The two proofs of a Meta webhook (FR-1302, FR-1303; specs/021 contracts/ingress.md V). Pure."""

from __future__ import annotations

import hashlib
import hmac
import subprocess

import pytest
from app.providers.channels.meta_webhook import (
    answer_handshake,
    claimed_signature,
    signature_matches,
    signer,
)

BODY = rb'{"object":"whatsapp_business_account","text":"\u0645\u0631\u062d\u0628\u0627"}'
SECRET = b"app-secret-of-a-test"


def _valid(body: bytes, secret: bytes, signature: str) -> bool:
    mac = signer(secret)
    for start in range(0, len(body), 7):  # As it arrives, in pieces.
        mac.update(body[start : start + 7])
    return signature_matches(mac, signature)


@pytest.fixture(scope="module")
def openssl_signature() -> str:
    out = subprocess.run(
        ["openssl", "dgst", "-sha256", "-hmac", SECRET.decode()],
        input=BODY, capture_output=True, check=True,
    )  # fmt: skip
    return out.stdout.decode().split()[-1]


def test_the_signature_another_tool_made(openssl_signature: str) -> None:
    assert _valid(BODY, SECRET, openssl_signature)


def test_what_changes_the_signature(openssl_signature: str) -> None:
    assert not _valid(BODY + b" ", SECRET, openssl_signature)
    assert not _valid(BODY.replace(b"5", b"6", 1), SECRET, openssl_signature)
    # The same text in another spelling is another body.
    assert not _valid(BODY.decode("unicode_escape").encode(), SECRET, openssl_signature)
    assert not _valid(BODY, b"another secret", openssl_signature)
    last = "0" if openssl_signature[-1] != "0" else "1"
    assert not _valid(BODY, SECRET, openssl_signature[:-1] + last)


def test_an_empty_secret_never_matches() -> None:
    assert not _valid(BODY, b"", hmac.new(b"", BODY, hashlib.sha256).hexdigest())


HEX = "0123456789abcdef" * 4


def test_the_header_is_read_once_and_strictly() -> None:
    assert claimed_signature([f"sha256={HEX}"]) == HEX


@pytest.mark.parametrize(
    "headers",
    [
        [], [f"sha256={HEX}"] * 2, [HEX], [f"sha256={HEX[:-1]}"], [f"sha256={HEX}0"],
        [f"sha256={HEX.upper()}"], [f"sha1={HEX[:40]}"], [f"SHA256={HEX}"], [f"sha256={HEX}\n"],
        [f" sha256={HEX}"], ["sha256="], [""], [f"sha256={'٠' * 64}"],
    ],
    ids=[
        "missing", "twice", "no name", "short", "long", "upper case", "sha1", "name in upper case",
        "new line", "space", "empty value", "empty", "other digits",
    ],
)  # fmt: skip
def test_a_malformed_header_claims_nothing(headers: list[str]) -> None:
    assert claimed_signature(headers) is None


GOOD = {"hub.mode": "subscribe", "hub.verify_token": "a token ة", "hub.challenge": "1158201444"}


def test_the_handshake_returns_the_challenge() -> None:
    assert answer_handshake(GOOD, "a token ة") == "1158201444"


@pytest.mark.parametrize(
    "changed",
    [
        {"hub.mode": "unsubscribe"}, {"hub.mode": None}, {"hub.verify_token": "a token"},
        {"hub.verify_token": None}, {"hub.verify_token": ""}, {"hub.challenge": None},
    ],
)  # fmt: skip
def test_a_wrong_handshake_gets_nothing(changed: dict[str, str | None]) -> None:
    query = {k: v for k, v in {**GOOD, **changed}.items() if v is not None}
    assert answer_handshake(query, "a token ة") is None


def test_an_empty_token_never_matches() -> None:
    assert answer_handshake({**GOOD, "hub.verify_token": ""}, "") is None
