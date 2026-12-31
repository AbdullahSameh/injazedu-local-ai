"""Which files a reply may have (CM-M2 T1545; FR-1537; specs/023 contracts/sending.md U3, D-CM-65).
The panel's `ReplyFileTest` reads the same cases."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from app.domain.communication.files import KINDS, MB, allowed

from tests.support.scripted_meta import examples

CASES: list[dict[str, Any]] = examples("reply_files")  # type: ignore[assignment]


def _asked(case: dict[str, Any], piece: int) -> bool:
    data = bytes.fromhex(case["starts"])
    size = len(data) if case["size"] is None else case["size"]
    pieces = (data[at : at + piece] for at in range(0, len(data), piece))
    return allowed(case["mime_type"], case["file"], size, pieces)


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
def test_a_file_is_what_its_first_bytes_say(case: dict[str, Any]) -> None:
    for piece in (1, 3, 4096):  # However it is read.
        assert _asked(case, piece) is case["allowed"]


def test_every_kind_has_a_case() -> None:
    assert {case["mime_type"] for case in CASES if case["allowed"]} == set(KINDS)


def test_only_the_beginning_is_read() -> None:
    def pieces() -> Iterator[bytes]:
        yield b"%PDF-1.7"
        raise AssertionError("read on")

    assert allowed("application/pdf", "a.pdf", 90 * MB, pieces())


def test_plain_text_is_read_to_its_end() -> None:
    assert not allowed("text/plain", "a.txt", 9, iter([b"hello", b"\0bye"]))


def test_a_type_that_nobody_gave() -> None:
    assert not allowed(None, "a.pdf", 5, iter([b"%PDF-"]))
