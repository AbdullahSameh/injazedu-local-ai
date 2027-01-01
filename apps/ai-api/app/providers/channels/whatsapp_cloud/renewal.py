"""An access token made valid for 60 more days (CM-M2, FR-1553; specs/023 contracts/asking-meta.md
T1, T2). Meta gives a new value, and the former one stays valid until its own end."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime

from app.providers.channels.base import Credentials, Secret
from app.providers.channels.whatsapp_cloud.account import ask_about, meaning
from app.providers.channels.whatsapp_cloud.graph import (
    Graph,
    MetaError,
    NoAnswer,
    Transport,
    within,
)

# G4. For the exchange and every question about the new value together.
RENEWAL_S = 60.0
EXCHANGE_S = 20.0
_TOKEN = re.compile(r"[\x21-\x7e]{1,2000}")
# What is wrong with an account, and not with a token.
_OF_THE_ACCOUNT = frozenset({"no_access", "account_disabled", "account_restricted"})


@dataclass(frozen=True)
class Renewal:
    """`token` is None unless `code` is `ok`. `expires_at` is None for one that never ends."""

    code: str
    token: Secret | None = None
    expires_at: datetime | None = None


async def renew(
    credentials: Credentials,
    transport: Transport,
    app_id: str,
    accounts: Mapping[str, str | None],
    ends: datetime,
) -> Renewal:
    """T2: the new value is asked about before it takes the place of the former, whose end is
    `ends`. `accounts` are all that use it, with what Meta last blocked them for: one that is
    restricted for a month must not cost the others their token."""
    try:
        return await within(RENEWAL_S, _renew(credentials, transport, app_id, accounts, ends))
    except MetaError as error:
        return Renewal(meaning(error))


async def _renew(
    credentials: Credentials,
    transport: Transport,
    app_id: str,
    accounts: Mapping[str, str | None],
    ends: datetime,
) -> Renewal:
    async with Graph(credentials, transport) as graph:
        answer = await graph.exchanged(credentials.token, seconds=EXCHANGE_S)
    value = answer.get("access_token")
    if not isinstance(value, str) or _TOKEN.fullmatch(value) is None:
        raise NoAnswer
    token = Secret(value)
    never, until = False, None
    async with Graph(replace(credentials, token=token), transport) as graph:
        for waba_id, blocked_for in accounts.items():
            about = await ask_about(graph, token, app_id, waba_id)
            known = about.code in _OF_THE_ACCOUNT and about.code == blocked_for
            if about.token is None or not (about.code == "ok" or known):
                return Renewal(about.code)
            never, until = about.token.never_ends, about.token.expires_at
    if not never and (until is None or until <= ends):
        return Renewal("other")
    return Renewal("ok", token, until)
