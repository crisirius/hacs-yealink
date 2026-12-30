"""Number platform for the Yealink T5x integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import YealinkError
from .coordinator import YealinkCoordinator
from .entity import YealinkAccountEntity, async_add_active_account_entities


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add the no-answer delay number entity for active SIP accounts."""
    coordinator: YealinkCoordinator = entry.runtime_data.coordinator
    known: set[str] = set()
    async_add_active_account_entities(
        coordinator,
        entry,
        known,
        async_add_entities,
        lambda account: [YealinkNoAnswerDelayNumber(coordinator, entry, account)],
    )


class YealinkNoAnswerDelayNumber(YealinkAccountEntity, NumberEntity):
    """Delay in seconds before no-answer forwarding starts."""

    _attr_translation_key = "forward_no_answer_delay"
    _attr_icon = "mdi:timer-outline"
    _attr_native_min_value = 0
    _attr_native_max_value = 120
    _attr_native_step = 1
    _attr_native_unit_of_measurement = "s"
    _attr_mode = NumberMode.BOX

    def __init__(
        self,
        coordinator: YealinkCoordinator,
        entry: ConfigEntry,
        account: dict[str, Any],
    ) -> None:
        super().__init__(
            coordinator,
            entry,
            account,
            f"account_{account['id']}_forward_no_answer_delay",
        )

    def _delay(self) -> int | None:
        data = self.coordinator.data
        if data is None:
            return None
        settings = data.forwards.get(self._account_id)
        if not settings:
            return None
        forward = settings.get("no_answer")
        if not isinstance(forward, dict):
            return None
        delay = forward.get("delay")
        return delay if isinstance(delay, int) else None

    @property
    def native_value(self) -> float | None:
        delay = self._delay()
        return float(delay) if delay is not None else None

    async def async_set_native_value(self, value: float) -> None:
        try:
            await self.coordinator.async_set_call_forward(
                self._account_id, "no_answer", delay=int(round(value))
            )
        except YealinkError as exc:
            raise HomeAssistantError(
                f"Could not set no-answer forward delay: {exc}"
            ) from exc
