"""The templates of an account, as Meta lists them (CM-M2, FR-1547; specs/023
contracts/asking-meta.md M)."""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass, field
from typing import Any

from app.providers.channels.whatsapp_cloud.account import meaning
from app.providers.channels.whatsapp_cloud.graph import Graph, MetaError, within
from app.providers.channels.whatsapp_cloud.values import meta_id, part, word, words

# Meta allows 6,000 for an account that it has verified. The worker keeps a question for two
# minutes, so all pages together must be done before that.
MOST_TEMPLATES = 6_000
READING_S = 90.0

_FIELDS = "id,name,language,status,category,parameter_format,components,quality_score"
_CATEGORIES = frozenset({"utility", "marketing", "authentication", "free_service"})
_FORMS = {"NAMED": "named", "POSITIONAL": "positional"}
_NAME = re.compile(r"[a-z0-9_]{1,512}")
_VARIABLE = re.compile(r"\{\{")


@dataclass(frozen=True)
class Template:
    meta_template_id: str
    name: str
    language: str
    category: str
    components: tuple[Any, ...] = field(repr=False)
    value_form: str
    status: str
    quality: str | None

    @property
    def content_hash(self) -> str:
        """M1: another hash is another version. The state and the quality are none of it."""
        content = [self.category, self.value_form, self.components]
        whole = json.dumps(content, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        return hashlib.sha256(whole.encode()).hexdigest()


@dataclass(frozen=True)
class TemplatesAnswer:
    """`complete` is False if Meta had more than we read. `templates` is None without a list."""

    code: str
    templates: tuple[Template, ...] | None = None
    complete: bool = True


async def read_templates(graph: Graph, waba_id: str) -> TemplatesAnswer:
    """M2: all pages, or none."""
    try:
        found = await within(
            READING_S,
            graph.listed(f"{waba_id}/message_templates", {"fields": _FIELDS}, MOST_TEMPLATES),
        )
    except MetaError as error:
        return TemplatesAnswer(meaning(error))
    templates = tuple(each for item in found.items if (each := _template(item)) is not None)
    return TemplatesAnswer("ok", templates, found.complete)


def _template(item: dict[str, Any]) -> Template | None:
    template_id, name = meta_id(item.get("id")), item.get("name")
    language, status = word(item.get("language")), word(item.get("status"))
    if template_id is None or not isinstance(name, str) or not _NAME.fullmatch(name):
        return None
    if language in (None, "other") or status is None:
        return None
    category = str(item.get("category")).lower()
    components = _clean(item.get("components"))
    parts = tuple(components) if isinstance(components, list) else ()
    form = _FORMS.get(str(item.get("parameter_format")), "positional")
    return Template(
        meta_template_id=template_id,
        name=name,
        language=str(language),
        category=category if category in _CATEGORIES else "other",
        components=parts,
        value_form=form if _VARIABLE.search(json.dumps(parts)) else "none",
        status=status,
        quality=word(part(item, "quality_score").get("score")),
    )


def _clean(value: Any, depth: int = 0) -> Any:
    """Without Meta's examples: some are addresses that change with every reading, and then each
    reading would make a new version. And only what the database can keep."""
    if depth > 12:
        return None
    if isinstance(value, dict):
        return {
            str(words(name, 100)): _clean(inner, depth + 1)
            for name, inner in value.items()
            if name != "example"
        }
    if isinstance(value, list):
        return [_clean(inner, depth + 1) for inner in value]
    if isinstance(value, str):
        return value.encode("utf-8", "ignore").decode().replace("\0", "")
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value if isinstance(value, bool | int | float) else None
