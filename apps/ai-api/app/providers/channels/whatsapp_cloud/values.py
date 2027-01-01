"""What Meta sends is input from outside (CM-M2; specs/023 contracts/asking-meta.md G6): each value
is checked for its form, and one that does not fit is none."""

from __future__ import annotations

import base64
import binascii
import re
import unicodedata
from datetime import UTC, datetime
from typing import Any

from app.domain.communication.events import clean_code

_ID = re.compile(r"[0-9]{5,25}")
_HEX = re.compile(r"[0-9a-fA-F]{64}")
# Arabic and Persian names need these two, and some emojis.
_JOINERS = "\u200c\u200d"
# Letters that show nothing, so a name of them looks empty.
_FILLERS = "\u115f\u1160\u2800\u3164\uffa0"


def meta_id(value: Any) -> str | None:
    """Meta's own ids are digits, as text."""
    return value if isinstance(value, str) and _ID.fullmatch(value) else None


def word(value: Any) -> str | None:
    """One of Meta's words. `other` if it is none that we could store."""
    return clean_code(value) if isinstance(value, str) and value else None


def words(value: Any, most: int) -> str | None:
    """A name or a number as people read it, in one line. The database takes neither a zero byte nor
    half a character."""
    if not isinstance(value, str):
        return None
    whole = value.encode("utf-8", "ignore").decode()
    line = "".join(" " if unicodedata.category(c) == "Cc" else c for c in whole)
    return line.strip()[:most].rstrip() or None


def name(value: Any, most: int) -> str | None:
    """What a customer calls themselves or a file. Without what nobody sees: it can turn the letters
    around, or make two names look the same (`ChannelRules::name()` does so in the panel)."""
    line = words(value, most) or ""
    seen = "".join(
        c
        for c in line
        if c in _JOINERS or (c not in _FILLERS and unicodedata.category(c) != "Cf")
    )
    return seen.strip() if seen.strip(f" {_JOINERS}") else None


def moment(value: Any) -> datetime | None:
    """Meta's times are seconds since 1970."""
    if type(value) is not int or value <= 0:
        return None
    try:
        return datetime.fromtimestamp(value, UTC)
    except (ValueError, OverflowError, OSError):
        return None


def file_hash(value: Any) -> str | None:
    """receiving.md F1: as hex, whichever of the two forms Meta uses."""
    if not isinstance(value, str):
        return None
    if _HEX.fullmatch(value):
        return value.lower()
    try:
        raw = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError):
        return None
    return raw.hex() if len(raw) == 32 else None


def items(value: Any) -> list[dict[str, Any]]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def part(value: Any, name: str) -> dict[str, Any]:
    """An object inside another one, or an empty one."""
    found = value.get(name) if isinstance(value, dict) else None
    return found if isinstance(found, dict) else {}
