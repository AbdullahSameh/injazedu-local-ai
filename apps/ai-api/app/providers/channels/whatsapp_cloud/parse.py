"""What a delivery of WhatsApp says (CM-M2-E1, FR-1520, FR-1524…FR-1529; specs/023
contracts/receiving.md P, W1). Pure: no clock, no database, no call.

Whoever owns an app can sign what they like, so nothing here trusts a form. What is wrong inside a
good body becomes nothing, or `unsupported`, and the body does not count as fully read.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from datetime import datetime
from typing import Any, Literal

from app.domain.communication.events import (
    AccountNews,
    Address,
    ChannelEvent,
    IdentityChange,
    InboundMessage,
    IncomingFile,
    JsonObject,
    OffersChoice,
    OtherEvent,
    ParsedBody,
    Place,
    Reaction,
    Status,
    StatusUpdate,
    UnreadableBody,
    UnreadableMessage,
)
from app.providers.channels.whatsapp_cloud.values import (
    file_hash,
    items,
    meta_id,
    moment,
    name,
    part,
    word,
    words,
)

# Meta's texts have at most 4,096 characters. Whoever signs their own can write longer ones.
MOST_TEXT = 10_000
MOST_NAME = 200
MOST_FILE_NAME = 240
MOST_CARDS = 20
MOST_NUMBERS = 10

_REFERENCE = re.compile(r"injaz:([0-9]{1,18})")
_USER_ID = re.compile(r"[A-Z]{2}\.[A-Za-z0-9.]{1,150}")
_PHONE = re.compile(r"[0-9]{5,20}")
_MESSAGE_ID = re.compile(r"[!-~]{1,512}")
_REFUSED = re.compile("[\x00\ud800-\udfff]")

_STATUSES: dict[str, Status] = {
    "sent": "sent", "delivered": "delivered", "read": "read", "failed": "failed", "played": "read",
}  # fmt: skip
# W1. The first is what is asked about, for every field that begins so.
_NEWS: tuple[tuple[Literal["connection", "templates"], tuple[str, ...]], ...] = (
    ("templates", ("message_template_", "template_category_update")),
    ("connection", ("phone_number_", "account_", "business_")),
)

Content = tuple[str | None, tuple[IncomingFile, ...]]


def reference(outbound_id: int) -> str:
    """Our own id of a reply, as Meta gives it back with every status (sending.md M1)."""
    return f"injaz:{outbound_id}"


def places(body: JsonObject) -> frozenset[Place]:
    """P1."""
    found = set()
    for entry in _entries(body):
        business = meta_id(entry.get("id"))
        changes = items(entry.get("changes"))
        found |= {Place(business, _number(change)) for change in changes} or {Place(business, None)}
    return frozenset(found)


def parse(body: JsonObject) -> ParsedBody:
    entries = _entries(body)
    events: list[ChannelEvent] = []
    complete = len(entries) == len(body["entry"])
    for entry in entries:
        business = meta_id(entry.get("id"))
        changes = items(entry.get("changes"))
        complete &= bool(changes) and len(changes) == len(entry["changes"])
        for change in changes:
            for event in _change(business, change):
                if event is None:
                    complete = False
                else:
                    events.append(event)
                    complete &= not (
                        isinstance(event, OtherEvent | UnreadableMessage)
                        or (isinstance(event, InboundMessage) and event.kind == "unsupported")
                    )
    return ParsedBody(tuple(events), complete)


def _entries(body: JsonObject) -> list[dict[str, Any]]:
    """P2."""
    if not isinstance(body, dict) or body.get("object") != "whatsapp_business_account":
        raise UnreadableBody
    if not isinstance(body.get("entry"), list):
        raise UnreadableBody
    return items(body["entry"])


def _number(change: dict[str, Any]) -> str | None:
    return meta_id(part(change.get("value"), "metadata").get("phone_number_id"))


def _change(business: str | None, change: dict[str, Any]) -> Iterator[ChannelEvent | None]:
    """None stands for something that could not be read, and is no message that is lost."""
    number = _number(change)
    field = change.get("field")
    if field == "user_preferences":
        yield from _choices(business, number, change.get("value"))
        return
    if field != "messages":
        about = _about(field)
        if about is None:
            yield OtherEvent(number, "unsupported", business)
        else:
            yield AccountNews(business, about, number)
        return
    value = change.get("value")
    if number is None or not isinstance(value, dict):
        yield UnreadableMessage(number, business)
        return
    names = _names(value)
    known = False
    for kind, read in (("messages", _message), ("statuses", _status)):
        given = value.get(kind)
        if given is None:
            continue
        known = True
        found = items(given)
        for _ in range(len(given) - len(found) if isinstance(given, list) else 1):
            yield UnreadableMessage(number, business) if kind == "messages" else None
        for item in found:
            yield from read(business, number, item, names)
    if not known:  # Meta's own errors, for example, which name no message.
        yield OtherEvent(number, "unsupported", business)


def _about(field: Any) -> Literal["connection", "templates"] | None:
    if isinstance(field, str):
        for about, beginnings in _NEWS:
            if field.startswith(beginnings):
                return about
    return None


def _choices(business: str | None, number: str | None, value: Any) -> Iterator[ChannelEvent | None]:
    """P10. None for each that could not be read, and for a delivery without any."""
    found = items(value.get("user_preferences")) if isinstance(value, dict) else []
    if number is None or not found:
        yield None
        return
    for item in found:
        said = item.get("value")
        at = _time(item)
        addresses = _addresses(item.get("user_id"), item.get("wa_id"))
        if (
            item.get("category") != "marketing_messages"
            or said not in ("stop", "resume")
            or at is None
            or not addresses
        ):
            yield None
            continue
        yield OffersChoice(number, at, addresses, said == "stop", business)


def _names(value: dict[str, Any]) -> dict[str, str]:
    """The profile's name by each address it was given for."""
    names: dict[str, str] = {}
    for contact in items(value.get("contacts")):
        called = name(part(contact, "profile").get("name"), MOST_NAME)
        for address in (contact.get("user_id"), contact.get("wa_id")):
            if called and isinstance(address, str):
                names[address] = called
    return names


# --- Messages ---


def _message(
    business: str | None, number: str, item: dict[str, Any], names: dict[str, str]
) -> Iterator[ChannelEvent | None]:
    if item.get("group_id") is not None:  # EC-13
        yield OtherEvent(number, "unsupported", business)
        return
    kind = item.get("type")
    at = _time(item)
    if kind == "system":
        yield _identity_change(business, number, item, at)
        return
    id_ = _message_id(item.get("id"))
    lost = UnreadableMessage(number, business)
    if id_ is None or at is None:
        yield lost
        return
    if kind == "reaction":
        reaction = part(item, "reaction")
        target = _message_id(reaction.get("message_id"))
        emoji = words(reaction.get("emoji"), 40)
        yield lost if target is None else Reaction(number, id_, at, target, emoji, business)
        return
    addresses = _addresses(item.get("from_user_id"), item.get("from"))
    if not addresses:
        yield lost
        return
    content = None
    if isinstance(kind, str) and kind in _CONTENT:
        stored, read = _CONTENT[kind]
        content = read(item)
    context = item.get("context")
    quoted = part(item, "context").get("id")
    reply_to = _message_id(quoted)
    said, files = content or (None, ())
    yield InboundMessage(
        account=number,
        provider_message_id=id_,
        occurred_at=at,
        addresses=addresses,
        kind="unsupported" if content is None else stored,
        text=said,
        profile_name=next((names[a.value] for a in addresses if a.value in names), None),
        files=files,
        reply_to=reply_to,
        business_account=business,
        unsupported_type=_unknown_type(kind, item) if content is None else None,
    )
    # P4: it is there, but not all that came with it.
    if (
        item.get("referral") is not None
        or (context is not None and not isinstance(context, dict))
        or (quoted is not None and reply_to is None)
        or (said is not None and len(said) == MOST_TEXT)
    ):
        yield None


def _identity_change(
    business: str | None, number: str, item: dict[str, Any], at: datetime | None
) -> ChannelEvent | None:
    """I4: somebody has a new WhatsApp ID. Every other notice of the system is nobody's message."""
    system = part(item, "system")
    former = _addresses(system.get("previous_user_id"), item.get("from"))
    current = _addresses(system.get("user_id"), system.get("wa_id"))
    both = all(any(a.kind == "wa_bsuid" for a in side) for side in (former, current))
    if at is None or not both:
        return OtherEvent(number, "unsupported", business)
    return IdentityChange(number, at, former, current, business)


def _unknown_type(kind: Any, item: dict[str, Any]) -> str:
    """Meta's word for it. Inside `unsupported` and `interactive` there is a better one."""
    inner = part(item, kind).get("type") if kind in ("unsupported", "interactive") else None
    return word(inner) or word(kind) or "other"


def _text(value: Any) -> str | None:
    """What somebody wrote, with its lines."""
    if not isinstance(value, str):
        return None
    return _REFUSED.sub("", value[:MOST_TEXT]) or None


def _written(item: dict[str, Any]) -> Content | None:
    said = _text(part(item, "text").get("body"))
    return None if said is None else (said, ())


def _file(kind: str) -> Callable[[dict[str, Any]], Content | None]:
    def read(item: dict[str, Any]) -> Content | None:
        file = part(item, kind)
        id_ = meta_id(file.get("id"))
        if id_ is None:
            return None
        size = file.get("file_size")
        return _text(file.get("caption")), (
            IncomingFile(
                provider_media_id=id_,
                mime_type=words(file.get("mime_type"), 100),
                size_bytes=size if type(size) is int and 0 < size < 2**40 else None,
                sha256=file_hash(file.get("sha256")),
                name=name(file.get("filename"), MOST_FILE_NAME),
            ),
        )

    return read


def _location(item: dict[str, Any]) -> Content | None:
    at = part(item, "location")
    both: list[Any] = [at.get("latitude"), at.get("longitude")]
    if not all(type(value) in (int, float) and abs(value) <= 360 for value in both):
        return None
    lines = (words(at.get("name"), 1000), words(at.get("address"), 1000), f"{both[0]}, {both[1]}")
    return "\n".join(line for line in lines if line), ()


def _cards(item: dict[str, Any]) -> Content | None:
    lines = []
    for card in items(item.get("contacts"))[:MOST_CARDS]:
        who = words(part(card, "name").get("formatted_name"), MOST_NAME)
        given = items(card.get("phones"))[:MOST_NUMBERS]
        numbers = ", ".join(
            number for phone in given if (number := words(phone.get("phone"), 40)) is not None
        )
        if who or numbers:
            lines.append(": ".join(each for each in (who, numbers) if each))
    return ("\n".join(lines), ()) if lines else None


def _pressed(item: dict[str, Any]) -> Content | None:
    said = _text(part(item, "button").get("text"))
    return None if said is None else (said, ())


def _chosen(item: dict[str, Any]) -> Content | None:
    answer = part(item, "interactive")
    kind = answer.get("type")
    if kind not in ("button_reply", "list_reply"):
        return None
    said = _text(part(answer, kind).get("title"))
    return None if said is None else (said, ())


# P3: Meta's type, our kind, and how it is read.
_CONTENT: dict[str, tuple[str, Callable[[dict[str, Any]], Content | None]]] = {
    "text": ("text", _written),
    "image": ("image", _file("image")),
    "video": ("video", _file("video")),
    "document": ("document", _file("document")),
    "audio": ("audio", _file("audio")),
    "sticker": ("sticker", _file("sticker")),
    "location": ("location", _location),
    "contacts": ("contacts", _cards),
    "button": ("button", _pressed),
    "interactive": ("button", _chosen),
}


# --- Statuses ---


def _status(
    business: str | None, number: str, item: dict[str, Any], _names: dict[str, str]
) -> Iterator[ChannelEvent | None]:
    """P5."""
    said = item.get("status")
    status = _STATUSES.get(said) if isinstance(said, str) else None
    id_ = _message_id(item.get("id"))
    at = _time(item)
    if status is None or id_ is None or at is None:
        yield None
        return
    errors = items(item.get("errors"))
    code = errors[0].get("code") if errors else None
    ours = item.get("biz_opaque_callback_data")
    found = _REFERENCE.fullmatch(ours) if isinstance(ours, str) else None
    yield StatusUpdate(
        account=number,
        provider_message_id=id_,
        status=status,
        occurred_at=at,
        reference=int(found[1]) if found else None,
        error_code=str(code) if type(code) is int and 0 <= code < 10**9 else None,
        pricing=_pricing(item.get("pricing")),
        business_account=business,
    )


def _pricing(value: Any) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    known: dict[str, Any] = {
        name: said
        for name in ("category", "pricing_model", "type")
        if (said := word(value.get(name))) is not None
    }
    if isinstance(value.get("billable"), bool):
        known["billable"] = value["billable"]
    return known or None


# --- Values ---


def _time(item: dict[str, Any]) -> datetime | None:
    """Meta writes the seconds as text."""
    given = item.get("timestamp")
    if isinstance(given, str) and given.isascii() and given.isdigit() and len(given) <= 12:
        return moment(int(given))
    return moment(given)


def _message_id(value: Any) -> str | None:
    return value if isinstance(value, str) and _MESSAGE_ID.fullmatch(value) else None


def _addresses(user_id: Any, phone: Any) -> tuple[Address, ...]:
    """P6. One of the two is enough."""
    found = []
    if isinstance(user_id, str) and _USER_ID.fullmatch(user_id):
        found.append(Address("wa_bsuid", user_id))
    if isinstance(phone, str) and _PHONE.fullmatch(phone):
        found.append(Address("wa_id", phone))
    return tuple(found)
