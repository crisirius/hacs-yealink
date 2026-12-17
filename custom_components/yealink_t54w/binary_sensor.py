"""Binary sensor platform for the Yealink T5x integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import CONF_ENABLE_RINGING
from .coordinator import YealinkCoordinator
from .entity import (
    YealinkAccountEntity,
    YealinkEntity,
    async_add_new_account_entities,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    runtime = entry.runtime_data
    coordinator: YealinkCoordinator = runtime.coordinator

    entities: list[BinarySensorEntity] = [
        OnlineBinarySensor(coordinator, entry),
        TalkingBinarySensor(coordinator, entry),
    ]

    if entry.options.get(CONF_ENABLE_RINGING, True):
        entities.append(RingingBinarySensor(coordinator, entry))

    if runtime.syslog is not None:
        entities.append(HeadsetConnectedBinarySensor(coordinator, entry))

    async_add_entities(entities)

    known_accounts: set[str] = set()
    async_add_new_account_entities(
        coordinator,
        entry,
        known_accounts,
        async_add_entities,
        lambda account: [AccountRegisteredBinarySensor(coordinator, entry, account)],
    )


class OnlineBinarySensor(YealinkEntity, BinarySensorEntity):
    """Whether the last poll of the phone succeeded."""

    _attr_translation_key = "online"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    def __init__(self, coordinator: YealinkCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry, "online")

    @property
    def available(self) -> bool:
        # This sensor must stay available to report an outage.
        return True

    @property
    def is_on(self) -> bool:
        return self.coordinator.last_update_success


class TalkingBinarySensor(YealinkEntity, BinarySensorEntity):
    """Whether the phone is currently in a call."""

    _attr_translation_key = "talking"
    _attr_device_class = BinarySensorDeviceClass.RUNNING
    _attr_icon = "mdi:phone-in-talk"

    def __init__(self, coordinator: YealinkCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry, "talking")

    @property
    def is_on(self) -> bool:
        return self.coordinator.data.talking


class RingingBinarySensor(YealinkEntity, BinarySensorEntity):
    """Whether the phone is ringing for an incoming call."""

    _attr_translation_key = "ringing"
    _attr_icon = "mdi:phone-ring"

    def __init__(self, coordinator: YealinkCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry, "ringing")

    @property
    def is_on(self) -> bool:
        return self.coordinator.data.ringing

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.data
        event = data.last_call_event if data else None
        return {
            "caller_number": event.get("number") if event else None,
            "caller_name": event.get("name") if event else None,
            "call_id": event.get("call_id") if event else None,
        }


class AccountRegisteredBinarySensor(YealinkAccountEntity, BinarySensorEntity):
    """Whether one SIP account is registered."""

    _attr_translation_key = "account_registered"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_icon = "mdi:account-check"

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
            f"account_{account.get('id')}_registered",
        )

    @property
    def is_on(self) -> bool:
        account = self._account
        return bool(account and account.get("registered"))


class HeadsetConnectedBinarySensor(YealinkEntity, BinarySensorEntity):
    """Whether a Bluetooth headset is connected."""

    _attr_translation_key = "headset_connected"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_icon = "mdi:headset"

    def __init__(self, coordinator: YealinkCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry, "headset_connected")

    @property
    def is_on(self) -> bool | None:
        headset = self.coordinator.data.headset
        if not headset:
            return None
        return bool(headset.get("connected"))
