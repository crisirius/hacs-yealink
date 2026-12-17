"""Integration setup and unload tests with a fake phone."""

from __future__ import annotations

from typing import Any

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

import custom_components.yealink_t54w as integration
from custom_components.yealink_t54w.const import (
    ACTION_URL_EVENTS,
    CONF_ENABLE_CALL_CONTROL,
    CONF_ENABLE_HEADSET,
    CONF_ENABLE_RINGING,
    CONF_HOST,
    CONF_PASSWORD,
    CONF_SCAN_INTERVAL,
    CONF_USERNAME,
    CONF_VERIFY_TLS,
    CONF_WEBHOOK_ID,
    DOMAIN,
)

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")


class FakePhone:
    host = "192.0.2.10"

    def __init__(self) -> None:
        self.login_calls = 0
        self.current = {"AUIncomingCall": "old-url"}
        self.writes: list[tuple[dict[str, str], str | None]] = []

    def login(self) -> None:
        self.login_calls += 1

    def info(self, idlist: list[str]) -> dict[str, Any]:
        return {
            "wui.device.phoneName": "T54W",
            "wui.device.firmware": "96.87.0.28",
            "wui.device.mac": "80:5E:0C:DE:42:1B",
            "wui.device.bTalking": "0",
        }

    def account_status(self) -> dict[str, Any]:
        return {}

    def account_info(self) -> list[dict[str, Any]]:
        return []

    def wifi_status(self) -> dict[str, Any]:
        return {}

    def calllog(self) -> dict[str, Any]:
        return {"calls": []}

    def dongle_status(self) -> dict[str, Any]:
        return {}

    def read_config(self, names: list[str], page: str | None = None) -> dict[str, str]:
        return {name: self.current.get(name, "") for name in names}

    def write_config(
        self, values: dict[str, str], page: str | None = None
    ) -> dict[str, Any]:
        self.writes.append((values, page))
        self.current.update(values)
        return {}


async def test_setup_provisions_action_urls_and_unload_restores_them(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    phone = FakePhone()
    monkeypatch.setattr(integration, "Yealink", lambda *args, **kwargs: phone)
    monkeypatch.setattr(integration, "local_ip_for_host", lambda host: "192.0.2.5")
    monkeypatch.setattr(integration, "_resolve_phone_ip", lambda host: "192.0.2.10")

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Desk phone",
        version=2,
        unique_id="805e0cde421b",
        data={
            CONF_HOST: "192.0.2.10",
            CONF_USERNAME: "admin",
            CONF_PASSWORD: "secret",
            CONF_VERIFY_TLS: False,
            CONF_WEBHOOK_ID: "b" * 64,
        },
        options={
            CONF_SCAN_INTERVAL: 30,
            CONF_ENABLE_CALL_CONTROL: False,
            CONF_ENABLE_HEADSET: False,
            CONF_ENABLE_RINGING: True,
        },
    )
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data is not None
    assert len(phone.writes) == 1
    values, page = phone.writes[0]
    assert page == "FeaturesActionUrl"
    assert set(values) == set(ACTION_URL_EVENTS)
    assert "?event=incoming" in values["AUIncomingCall"]
    assert "b" * 64 in values["AUIncomingCall"]

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.NOT_LOADED
    assert phone.writes[-1][0]["AUIncomingCall"] == "old-url"
