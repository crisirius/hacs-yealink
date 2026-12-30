"""Text platform for the Yealink T5x integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.text import TextEntity, TextMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import YealinkError
from .const import FORWARD_MODES, call_control_enabled
from .coordinator import YealinkCoordinator
from .entity import (
    YealinkAccountEntity,
    YealinkEntity,
    async_add_active_account_entities,
)
from .runtime import YealinkRuntime


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add the dial text entity and forward-target texts for this phone."""
    runtime = entry.runtime_data
    coordinator: YealinkCoordinator = runtime.coordinator
    if call_control_enabled(entry.options):
        async_add_entities([YealinkDialTextEntity(coordinator, entry)])
    known: set[str] = set()
    async_add_active_account_entities(
        coordinator,
        entry,
        known,
        async_add_entities,
        lambda account: [
            YealinkForwardTargetTextEntity(coordinator, entry, account, mode)
            for mode in FORWARD_MODES
        ],
    )


class YealinkDialTextEntity(YealinkEntity, TextEntity):
    """Text holding a phone number to dial on the phone."""

    _attr_translation_key = "dial_number"

    def __init__(
        self,
        coordinator: YealinkCoordinator,
        entry: ConfigEntry,
    ) -> None:
        super().__init__(coordinator, entry, "dial_number")
        self._attr_native_value = None
        self._attr_mode = TextMode.TEXT

    @property
    def _runtime(self) -> YealinkRuntime:
        return self._entry.runtime_data

    @property
    def native_value(self) -> str | None:
        value = (self._runtime.dial_number or "").strip()
        return value or None

    async def async_set_value(self, value: str) -> None:
        """Set the number to dial and place the call."""
        number = (value or "").strip()
        if not number:
            raise HomeAssistantError("The dial number must not be empty")
        runtime = self._runtime
        try:
            await self.hass.async_add_executor_job(runtime.client.dial, number, "Auto")
        except YealinkError as exc:
            raise HomeAssistantError(f"Phone dial failed: {exc}") from exc
        # Only show the number once the phone accepted the call, otherwise a
        # failed dial would leave a misleading value in the entity.
        runtime.dial_number = number
        self.async_write_ha_state()
        await runtime.coordinator.async_request_refresh()


class YealinkForwardTargetTextEntity(YealinkAccountEntity, TextEntity):
    """Target number for one call-forward mode of one SIP account."""

    _attr_mode = TextMode.TEXT
    _attr_native_min = 0
    _attr_native_max = 32
    _attr_icon = "mdi:phone-forward"

    def __init__(
        self,
        coordinator: YealinkCoordinator,
        entry: ConfigEntry,
        account: dict[str, Any],
        mode: str,
    ) -> None:
        super().__init__(
            coordinator,
            entry,
            account,
            f"account_{account['id']}_forward_{mode}_target",
        )
        self._mode = mode
        self._attr_translation_key = f"forward_{mode}_target"

    @property
    def native_value(self) -> str | None:
        data = self.coordinator.data
        if data is None:
            return None
        settings = data.forwards.get(self._account_id) or {}
        forward = settings.get(self._mode)
        if not isinstance(forward, dict):
            return None
        target = str(forward.get("target") or "").strip()
        return target or None

    async def async_set_value(self, value: str) -> None:
        target = (value or "").strip()
        try:
            await self.coordinator.async_set_call_forward(
                self._account_id, self._mode, target=target
            )
        except YealinkError as exc:
            raise HomeAssistantError(
                f"Could not set {self._mode} forward target: {exc}"
            ) from exc
