"""Base entity for the Yealink T5x integration."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.device_registry import (
    CONNECTION_NETWORK_MAC,
    DeviceInfo,
)
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_HOST, DOMAIN, MANUFACTURER, format_mac
from .coordinator import YealinkCoordinator
from .model import account_by_id, is_active_account, new_accounts


class YealinkEntity(CoordinatorEntity[YealinkCoordinator]):
    """Base class that ties an entity to the phone device."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: YealinkCoordinator,
        entry: ConfigEntry,
        key: str,
    ) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_{key}"

    @property
    def device_info(self) -> DeviceInfo:
        data = self.coordinator.data
        phone: dict[str, Any] = data.phone if data else {}
        mac = format_mac(phone.get("mac") or "")
        return DeviceInfo(
            identifiers={(DOMAIN, self._entry.unique_id or self._entry.entry_id)},
            connections={(CONNECTION_NETWORK_MAC, mac)} if mac else set(),
            manufacturer=MANUFACTURER,
            model=phone.get("name") or "T5x",
            name=self._entry.title,
            sw_version=phone.get("firmware") or None,
            hw_version=phone.get("hardware") or None,
            serial_number=phone.get("mac") or None,
            configuration_url=f"https://{self._entry.data[CONF_HOST]}",
        )

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success


class YealinkAccountEntity(YealinkEntity):
    """Base for per-SIP-account entities.

    The live account is looked up on every access, so entities survive an
    account disappearing from and returning to the phone configuration.
    """

    def __init__(
        self,
        coordinator: YealinkCoordinator,
        entry: ConfigEntry,
        account: dict[str, Any],
        key: str,
    ) -> None:
        super().__init__(coordinator, entry, key)
        self._account_id = str(account.get("id"))
        self._attr_translation_placeholders = {
            "account": account.get("label") or f"Line {self._account_id}"
        }

    @property
    def _account(self) -> dict[str, Any] | None:
        return account_by_id(self.coordinator.data.accounts, self._account_id)

    @property
    def available(self) -> bool:
        return super().available and self._account is not None


def async_add_new_account_entities(
    coordinator, entry, known, async_add_entities, build_entities
):
    """Add entities for accounts that appear after setup, then listen for more."""

    def _add_new_accounts() -> None:
        if coordinator.data is None:
            return
        new = new_accounts(coordinator.data.accounts, known)
        if not new:
            return
        entities = []
        for account in new:
            known.add(str(account["id"]))
            entities.extend(build_entities(account))
        async_add_entities(entities)

    _add_new_accounts()
    entry.async_on_unload(coordinator.async_add_listener(_add_new_accounts))


def async_add_active_account_entities(
    coordinator, entry, known, async_add_entities, build_entities
):
    """Add entities only for active accounts, including ones active later."""

    def _add_new_accounts() -> None:
        if coordinator.data is None:
            return
        active = [
            account
            for account in coordinator.data.accounts
            if is_active_account(account)
        ]
        new = new_accounts(active, known)
        if not new:
            return
        entities = []
        for account in new:
            entities.extend(build_entities(account))
        async_add_entities(entities)

    _add_new_accounts()
    entry.async_on_unload(coordinator.async_add_listener(_add_new_accounts))
