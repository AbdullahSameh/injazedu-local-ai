"""The channels this system can use. None until CM-M2, so production receives and sends nothing
(EC-15): a delivery waits, and a reply is rejected with `no_adapter`."""

from __future__ import annotations

from collections.abc import Mapping

from app.domain.communication.events import Provider
from app.providers.channels.base import ChannelAdapter

CHANNELS: Mapping[Provider, ChannelAdapter] = {}
