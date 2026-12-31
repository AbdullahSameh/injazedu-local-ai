"""WhatsApp as a channel (CM-M2-E1, D-CM-44; specs/020 contracts/messaging-core.md A). Each call
opens its own line to Meta with the credentials that it was given, and closes it."""

from __future__ import annotations

from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager

from app.domain.communication.events import (
    Follow,
    JsonObject,
    ParsedBody,
    Place,
    Provider,
    SendOutcome,
    SendRequest,
    UploadOutcome,
)
from app.domain.communication.files import KINDS
from app.providers.channels import meta_webhook
from app.providers.channels.base import (
    AccountRef,
    Capabilities,
    Credentials,
    MediaRef,
    MediaStream,
    OutgoingStream,
)
from app.providers.channels.whatsapp_cloud import errors, media, parse, send
from app.providers.channels.whatsapp_cloud.graph import Graph, Transport, new_transport


class WhatsAppCloud:
    def __init__(self, transport: Transport = new_transport) -> None:
        self._transport = transport

    @property
    def provider(self) -> Provider:
        return "whatsapp_cloud"

    def verify_handshake(self, query: Mapping[str, str], verify_token: str) -> str | None:
        return meta_webhook.answer_handshake(query, verify_token)

    def verify_signature(
        self, raw_body: bytes, headers: Mapping[str, str], app_secret: bytes
    ) -> bool:
        given = headers.get(meta_webhook.SIGNATURE_HEADER)
        claimed = meta_webhook.claimed_signature([] if given is None else [given])
        if claimed is None:
            return False
        mac = meta_webhook.signer(app_secret)
        mac.update(raw_body)
        return meta_webhook.signature_matches(mac, claimed)

    def places(self, body: JsonObject) -> frozenset[Place]:
        return parse.places(body)

    def parse(self, body: JsonObject) -> ParsedBody:
        return parse.parse(body)

    async def send(
        self, account: AccountRef, credentials: Credentials, request: SendRequest
    ) -> SendOutcome:
        async with Graph(credentials, self._transport) as graph:
            return await send.send(graph, account, request)

    async def upload_media(
        self, account: AccountRef, credentials: Credentials, file: OutgoingStream
    ) -> UploadOutcome:
        async with Graph(credentials, self._transport) as graph:
            return await send.upload(graph, account, file)

    def follows(self, code: str) -> Follow | None:
        return errors.follows(code)

    @asynccontextmanager
    async def fetch_media(
        self, account: AccountRef, credentials: Credentials, ref: MediaRef
    ) -> AsyncIterator[MediaStream]:
        async with (
            Graph(credentials, self._transport) as graph,
            media.download(graph, account.external_id, ref.provider_media_id) as stream,
        ):
            yield stream

    def capabilities(self) -> Capabilities:
        return Capabilities(4096, True, frozenset(KINDS))
