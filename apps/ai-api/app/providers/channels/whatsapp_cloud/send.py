"""One reply, as WhatsApp gets it, and what its answer means (CM-M2-E1, FR-1536, FR-1539…FR-1542;
specs/023 contracts/sending.md M, U, E)."""

from __future__ import annotations

import logging
import re
from typing import Any
from urllib.parse import quote

from app.domain.communication.events import (
    Accepted,
    Address,
    OutgoingFile,
    Rejected,
    SendOutcome,
    SendRequest,
    TemplateContent,
    Unknown,
    Uploaded,
    UploadOutcome,
)
from app.domain.communication.files import KINDS, MB
from app.domain.communication.sending import SEND_TIMEOUT_S, UPLOAD_BEGINS_S, UPLOAD_MOST_S
from app.domain.communication.templates import body_values, needs
from app.providers.channels.base import AccountRef, OutgoingStream
from app.providers.channels.whatsapp_cloud.errors import means
from app.providers.channels.whatsapp_cloud.graph import (
    Graph,
    MetaError,
    NoConnection,
    Refused,
)
from app.providers.channels.whatsapp_cloud.parse import reference
from app.providers.channels.whatsapp_cloud.values import words

logger = logging.getLogger(__name__)

# E: how long a reply waits when Meta says so.
PAIR_S = 64
RATE_S = 30
LIMIT_S = 3600
_PHONES = frozenset({"phone", "wa_id"})
_BARE_PERCENT = re.compile(r"%(?![0-9A-Fa-f]{2})")


async def send(graph: Graph, account: AccountRef, request: SendRequest) -> SendOutcome:
    if not request.to:
        return Rejected("no_address")
    try:
        body = message(account, request)
    except Exception as exc:  # noqa: BLE001 — a fault of ours, and nothing has left (E3)
        logger.error("a message could not be written (%s)", type(exc).__name__)
        return Rejected("error", provably_not_sent=True)
    try:
        answer = await graph.post(
            f"{account.external_id}/messages", body, seconds=SEND_TIMEOUT_S
        )
    except NoConnection:
        return Rejected("no_connection", retryable=True, provably_not_sent=True)
    except Refused as error:
        return refused(error.code)
    except MetaError:
        return Unknown("no_answer")
    sent = answer.get("messages")
    first = sent[0] if isinstance(sent, list) and sent and isinstance(sent[0], dict) else {}
    number = words(first.get("id"), 500)
    # M6. Meta has taken it, and nobody can say as what.
    return Unknown("no_id") if number is None else Accepted(number)


async def upload(graph: Graph, account: AccountRef, file: OutgoingStream) -> UploadOutcome:
    """U5: whatever happens here, nobody got a message."""
    seconds = min(UPLOAD_BEGINS_S + file.size_bytes / MB, UPLOAD_MOST_S)
    try:
        answer = await graph.upload(
            f"{account.external_id}/media", {"messaging_product": "whatsapp"}, file, seconds=seconds
        )
    except Refused as error:
        outcome = refused(error.code)
        if isinstance(outcome, Unknown):
            return Rejected(outcome.reason, retryable=True, provably_not_sent=True)
        assert isinstance(outcome, Rejected)
        return outcome
    except MetaError:
        return Rejected("no_answer", retryable=True, provably_not_sent=True)
    media_id = words(answer.get("id"), 200)
    if media_id is None:
        return Rejected("no_id", retryable=True, provably_not_sent=True)
    return Uploaded(media_id)


def refused(code: int) -> SendOutcome:
    """E1, E2: Meta says no, and the code says what that means for the reply."""
    match means(code):
        case "unknown":
            return Unknown(str(code))
        case "temporary":
            return Rejected(str(code), retryable=True, provably_not_sent=True)
        case "pair":
            return _waits(code, "PAIR_RATE", PAIR_S)
        case "too_fast":
            return _waits(code, "THROUGHPUT", RATE_S)
        case "limit":
            return _waits(code, "THROUGHPUT", LIMIT_S)
    return Rejected(str(code), provably_not_sent=True)


def _waits(code: int, rule: Any, seconds: int) -> Rejected:
    return Rejected(
        str(code), retryable=True, provably_not_sent=True, retry_after_s=seconds, waits=rule
    )


# --- The body ---


def message(account: AccountRef, request: SendRequest) -> dict[str, Any]:
    """M1…M4."""
    body: dict[str, Any] = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        **_recipient(request.to[0]),
        "biz_opaque_callback_data": reference(request.reference),
    }
    if account.business_account is not None:
        body["messaging_account_id"] = account.business_account
    if request.reply_to is not None:
        body["context"] = {"message_id": request.reply_to}
    if request.template is not None:
        return body | {"type": "template", "template": _template(request.template, request.file)}
    if request.file is not None:
        kind, media = _media(request.file)
        if request.text is not None:
            media["caption"] = request.text
        return body | {"type": kind, kind: media}
    return body | {"type": "text", "text": {"body": request.text, "preview_url": False}}


def _recipient(address: Address) -> dict[str, str]:
    """M2: never both. If both were there, Meta would take the number, whoever has it now."""
    return {"to" if address.kind in _PHONES else "recipient": address.value}


def _media(file: OutgoingFile) -> tuple[str, dict[str, Any]]:
    kind = KINDS[file.mime_type].shown_as
    media: dict[str, Any] = {"id": file.provider_media_id}
    if kind == "document" and file.name is not None:
        media["filename"] = file.name
    return kind, media


def _template(template: TemplateContent, file: OutgoingFile | None) -> dict[str, Any]:
    """Only parts that need something. The rules have made sure that the values fit (P2)."""
    wanted = needs(template.components)
    if wanted is None:
        raise ValueError("a template that cannot be sent")
    parts: list[dict[str, Any]] = []
    if wanted.file is not None and file is not None:
        kind, media = _media(file)
        parts.append({"type": "header", "parameters": [{"type": kind, kind: media}]})
    if wanted.header:
        values = zip(wanted.header, template.params["header"], strict=True)
        parts.append({"type": "header", "parameters": [_text(*value) for value in values]})
    if wanted.body:
        body = [_text(*value) for value in body_values(wanted, template.params)]
        parts.append({"type": "body", "parameters": body})
    for place, name in wanted.buttons:
        value = _in_address(template.params["buttons"][str(place)])
        parts.append({
            "type": "button", "sub_type": "url", "index": str(place),
            "parameters": [_text(name, value)],
        })  # fmt: skip
    content: dict[str, Any] = {"name": template.name, "language": {"code": template.language}}
    return content | ({"components": parts} if parts else {})


def _text(name: str, value: str) -> dict[str, str]:
    named = {} if name.isdecimal() else {"parameter_name": name}
    return {"type": "text", **named, "text": value}


def _in_address(value: str) -> str:
    """Meta does not do it for us. What a person has already written so, stays."""
    return quote(_BARE_PERCENT.sub("%25", value.strip()), safe="/?=&%")
