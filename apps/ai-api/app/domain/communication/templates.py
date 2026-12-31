"""What a template needs, and whether it has it (CM-M2, FR-1536, FR-1547; specs/023
contracts/sending.md M4, M5). Pure. The panel's form reads the same from the same stored template
(`App\\Support\\TemplateValues`), and `tests/fixtures/meta/template_values.json` holds both to it.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

FileHeader = Literal["image", "document"]

_VALUE = re.compile(r"\{\{\s*([A-Za-z0-9_]+)\s*\}\}")
# Meta's longest text of a template. Whether a value fits its place, Meta says (132005, 132018).
MOST_CHARS = 1024
_FILE_HEADERS: dict[str, FileHeader] = {"IMAGE": "image", "DOCUMENT": "document"}
# A button that needs nothing from us. Those for codes, catalogues, flows and calls need more than
# this system can give.
_PLAIN_BUTTONS = frozenset({"QUICK_REPLY", "PHONE_NUMBER"})


@dataclass(frozen=True)
class Needs:
    """The names of the values, in the order in which they stand. Numbers for a template whose
    values have none. `buttons`: the place of each button with a value in its address."""

    file: FileHeader | None = None
    header: tuple[str, ...] = ()
    body: tuple[str, ...] = ()
    buttons: tuple[tuple[int, str], ...] = ()


def needs(components: Sequence[Any]) -> Needs | None:
    """None for a template that we cannot send: it has a part that we do not know."""
    file: FileHeader | None = None
    header: tuple[str, ...] = ()
    body: tuple[str, ...] = ()
    buttons: tuple[tuple[int, str], ...] = ()
    for part in components:
        if not isinstance(part, Mapping):
            return None
        match part.get("type"):
            case "HEADER" if part.get("format") == "TEXT":
                header = _values(part.get("text"))
            case "HEADER":
                file = _FILE_HEADERS.get(str(part.get("format")))
                if file is None:
                    return None
            case "BODY":
                body = _values(part.get("text"))
            case "FOOTER":
                pass
            case "BUTTONS":
                found = _buttons(part.get("buttons"))
                if found is None:
                    return None
                buttons = found
            case _:
                return None
    if len(header) > 1:
        return None
    return Needs(file, header, body, buttons)


def template_fits(components: Sequence[Any], params: Mapping[str, Any], file: str | None) -> bool:
    """P2: nothing is missing and nothing is too much. `file` is the kind of the one that goes with
    it, if there is one."""
    wanted = needs(components)
    if wanted is None or wanted.file != file or not set(params) <= {"header", "body", "buttons"}:
        return False
    return (
        _in_order(wanted.header, params.get("header", []))
        and _body_fits(wanted.body, params.get("body", []))
        and _by_name({str(place) for place, _ in wanted.buttons}, params.get("buttons", {}))
    )


def body_values(wanted: Needs, params: Mapping[str, Any]) -> list[tuple[str, str]]:
    """Name and value, in the template's order. Only for one that fits."""
    given = params.get("body", [])
    if isinstance(given, Mapping):
        return [(name, given[name]) for name in wanted.body]
    return list(zip(wanted.body, given, strict=True))


def _values(content: Any) -> tuple[str, ...]:
    """Each once. Those with numbers in their order, the others as they come."""
    found = tuple(dict.fromkeys(_VALUE.findall(content if isinstance(content, str) else "")))
    return tuple(sorted(found, key=int)) if all(n.isdecimal() for n in found) else found


def _buttons(items: Any) -> tuple[tuple[int, str], ...] | None:
    if not isinstance(items, list):
        return None
    wanted: list[tuple[int, str]] = []
    for place, button in enumerate(items):
        kind = button.get("type") if isinstance(button, Mapping) else None
        if kind == "URL":
            names = _values(button.get("url"))
            if len(names) > 1:
                return None
            wanted += [(place, name) for name in names]
        elif kind not in _PLAIN_BUTTONS:
            return None
    return tuple(wanted)


def _in_order(names: Sequence[str], given: Any) -> bool:
    return isinstance(given, list) and len(given) == len(names) and all(map(_good, given))


def _by_name(names: Collection[str], given: Any) -> bool:
    given = {} if given == [] else given  # PHP writes an empty object so.
    return (
        isinstance(given, Mapping)
        and set(given) == set(names)
        and all(map(_good, given.values()))
    )


def _body_fits(names: tuple[str, ...], given: Any) -> bool:
    """A list for values with numbers, and an object for those with names."""
    if all(name.isdecimal() for name in names) and _in_order(names, given):
        return True
    return _by_name(names, given)


def _good(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip()) and len(value) <= MOST_CHARS
