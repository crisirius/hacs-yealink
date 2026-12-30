"""Switch platform for the Yealink T5x integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import YealinkError
from .const import FORWARD_MODES
from .coordinator import YealinkCoordinator
from .entity import YealinkAccountEntity, async_add_active_account_entities


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add DND and forward switches for active SIP accounts."""
    coordinator: YealinkCoordinator = entry.runtime_data.coordinator
    known: set[str] = set()
    async_add_active_account_entities(
        coordinator,
        entry,
        known,
        async_add_entities,
        lambda account: [
            YealinkDndSwitch(coordinator, entry, account),
            *[
                YealinkForwardSwitch(coordinator, entry, account, mode)
                for mode in FORWARD_MODES
            ],
        ],
    )


class _AccountSettingsSwitch(YealinkAccountEntity, SwitchEntity):
    """Base for per-account switches backed by coordinator data."""

    @property
    def _account_settings(self) -> dict[str, Any] | None:
        data = self.coordinator.data
        if data is None:
            return None
        return data.forwards.get(self._account_id)

    @property
    def is_on(self) -> bool | None:
        return None


class YealinkDndSwitch(_AccountSettingsSwitch):
    """Whether DND is enabled for one SIP account."""

    _attr_translation_key = "dnd"
    _attr_icon = "mdi:phone-off"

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
            f"account_{account['id']}_dnd",
        )

    @property
    def is_on(self) -> bool | None:
        settings = self._account_settings
        if settings is None:
            return None
        return bool(settings.get("dnd"))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        settings = self._account_settings or {}
        return {"mode": settings.get("dnd_mode")}

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set(False)

    async def _set(self, enabled: bool) -> None:
        try:
            await self.coordinator.async_set_dnd(self._account_id, enabled)
        except YealinkError as exc:
            raise HomeAssistantError(f"Could not change DND: {exc}") from exc


class YealinkForwardSwitch(_AccountSettingsSwitch):
    """Whether one call-forward mode is enabled for one SIP account."""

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
            f"account_{account['id']}_forward_{mode}",
        )
        self._mode = mode
        self._attr_translation_key = f"forward_{mode}"

    @property
    def _forward_settings(self) -> dict[str, Any] | None:
        settings = self._account_settings
        if settings is None:
            return None
        forward = settings.get(self._mode)
        return forward if isinstance(forward, dict) else None

    @property
    def is_on(self) -> bool | None:
        forward = self._forward_settings
        if forward is None:
            return None
        return bool(forward.get("enabled"))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        settings = self._account_settings or {}
        forward = self._forward_settings or {}
        attributes: dict[str, Any] = {
            "mode": settings.get("forward_mode"),
            "target": forward.get("target", ""),
        }
        if self._mode == "no_answer":
            attributes["delay"] = forward.get("delay", 0)
        return attributes

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set(False)

    async def _set(self, enabled: bool) -> None:
        try:
            await self.coordinator.async_set_call_forward(
                self._account_id, self._mode, enabled=enabled
            )
        except YealinkError as exc:
            raise HomeAssistantError(
                f"Could not change {self._mode} forward: {exc}"
            ) from exc
