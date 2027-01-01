"""The channels this system can use. Only the worker loads them (CM-M2; specs/023
contracts/asking-meta.md N1)."""

from __future__ import annotations

from collections.abc import Mapping

from app.domain.communication.events import Provider
from app.providers.channels.base import ChannelAdapter
from app.providers.channels.whatsapp_cloud.channel import WhatsAppCloud

CHANNELS: Mapping[Provider, ChannelAdapter] = {"whatsapp_cloud": WhatsAppCloud()}
