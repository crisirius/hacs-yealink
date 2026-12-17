"""Event platform for the Yealink T5x integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.event import EventEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import YealinkCoordinator
from .entity import YealinkEntity
from .model import CALL_EVENT_TYPES


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add the call event entity for one phone."""
    coordinator: YealinkCoordinator = entry.runtime_data.coordinator
    async_add_entities([YealinkCallEventEntity(coordinator, entry)])


class YealinkCallEventEntity(YealinkEntity, EventEntity):
    """Fire a Home Assistant event for every pushed call event.

    The listener (not the coordinator poll) drives this entity, so it only
    fires when the phone really pushed an Action URL call event.
    """

    _attr_translation_key = "call"
    _attr_event_types = list(CALL_EVENT_TYPES)

    def __init__(self, coordinator: YealinkCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry, "call")

    async def async_added_to_hass(self) -> None:
        """Subscribe to the coordinator's pushed call events."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self.coordinator.async_add_call_event_listener(self._handle_call_event)
        )

    @callback
    def _handle_call_event(self, event: dict[str, Any]) -> None:
        """Fire the event entity for one normalized call event."""
        self._trigger_event(
            event["type"],
            {
                "event": event["type"],
                "number": event.get("number", ""),
                "name": event.get("name", ""),
                "local": event.get("local", ""),
                "call_id": event.get("call_id", ""),
            },
        )
        self.async_write_ha_state()
