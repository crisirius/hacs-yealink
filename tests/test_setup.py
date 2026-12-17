"""Integration setup and unload tests with a fake phone."""

from __future__ import annotations

from typing import Any

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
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
        self.dialed: list[tuple[str, str]] = []
        self.calls: list[dict[str, Any]] = [
            {
                "type": "1",
                "remote_name": "+4930123456",
                "remote_display": "",
                "datetime": "2026.12.17_10.00.00",
                "duration": "00:00:00",
                "local_name": "100",
                "local_server": "sip.example.com",
            },
            {
                "type": "3",
                "remote_name": "+491701234567",
                "remote_display": "Missed",
                "datetime": "2026.12.16_09.00.00",
                "duration": "00:00:00",
                "local_name": "100",
                "local_server": "sip.example.com",
            },
        ]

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
        return {"calls": self.calls}

    def dial(self, number: str, account: str = "Auto") -> dict[str, Any]:
        self.dialed.append((number, account))
        return {}

    def ensure_action_uri_ip(self, ip: str) -> bool:
        return False

    def remove_action_uri_ip(self, ip: str) -> bool:
        return False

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


async def _setup_phone(
    hass: HomeAssistant,
    monkeypatch: pytest.MonkeyPatch,
    *,
    call_control: bool = False,
) -> tuple[MockConfigEntry, FakePhone]:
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
            CONF_ENABLE_CALL_CONTROL: call_control,
            CONF_ENABLE_HEADSET: False,
            CONF_ENABLE_RINGING: True,
        },
    )
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry, phone


async def test_setup_provisions_action_urls_and_unload_restores_them(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    entry, phone = await _setup_phone(hass, monkeypatch)

    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data is not None
    assert len(phone.writes) == 1
    values, page = phone.writes[0]
    assert page == "FeaturesActionUrl"
    assert set(values) == set(ACTION_URL_EVENTS)
    assert "?event=incoming" in values["AUIncomingCall"]
    assert "b" * 64 in values["AUIncomingCall"]
    assert "remote=$remote" in values["AUIncomingCall"]
    assert "display_remote=$display_remote" in values["AUIncomingCall"]
    assert "local=$local" in values["AUIncomingCall"]
    assert "call_id=$call_id" in values["AUIncomingCall"]

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.NOT_LOADED
    assert phone.writes[-1][0]["AUIncomingCall"] == "old-url"


async def test_call_log_sensor_exposes_the_recent_calls(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    entry, _phone = await _setup_phone(hass, monkeypatch)
    registry = er.async_get(hass)

    entity_id = registry.async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_call_log"
    )
    assert entity_id is not None
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == "2"
    calls = state.attributes["calls"]
    assert calls[0]["number"] == "+4930123456"
    assert calls[0]["direction"] == "Dialed"
    assert calls[1]["number"] == "+491701234567"
    assert calls[1]["direction"] == "Missed"


async def test_redial_service_dials_the_latest_call(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    _entry, phone = await _setup_phone(hass, monkeypatch, call_control=True)

    await hass.services.async_call(DOMAIN, "redial", {}, blocking=True)

    assert phone.dialed == [("+4930123456", "Auto")]


async def test_redial_service_filters_by_direction(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    _entry, phone = await _setup_phone(hass, monkeypatch, call_control=True)

    await hass.services.async_call(
        DOMAIN, "redial", {"direction": "missed", "account": "1"}, blocking=True
    )

    assert phone.dialed == [("+491701234567", "1")]


async def test_redial_service_requires_a_matching_call(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    entry, phone = await _setup_phone(hass, monkeypatch, call_control=True)
    entry.runtime_data.coordinator.data.call_log = []

    with pytest.raises(HomeAssistantError, match="No matching call"):
        await hass.services.async_call(
            DOMAIN, "redial", {"direction": "missed"}, blocking=True
        )

    assert phone.dialed == []


async def test_call_event_entity_fires_for_webhook(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    entry, _phone = await _setup_phone(hass, monkeypatch)
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id("event", DOMAIN, f"{entry.entry_id}_call")
    assert entity_id is not None

    coordinator = entry.runtime_data.coordinator
    coordinator.async_handle_call_event(
        "incoming",
        {
            "remote": "+491701234567",
            "display_remote": "Alice",
            "local": "100",
            "call_id": "c1",
        },
    )
    await hass.async_block_till_done()

    state = hass.states.get(entity_id)
    assert state is not None
    assert state.attributes["event_type"] == "incoming"
    assert state.attributes["number"] == "+491701234567"
    assert state.attributes["name"] == "Alice"


async def test_call_status_and_ringing_expose_caller_attributes(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    entry, _phone = await _setup_phone(hass, monkeypatch)
    registry = er.async_get(hass)
    status_id = registry.async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_status"
    )
    ringing_id = registry.async_get_entity_id(
        "binary_sensor", DOMAIN, f"{entry.entry_id}_ringing"
    )
    assert status_id is not None
    assert ringing_id is not None

    status = hass.states.get(status_id)
    assert status.attributes["last_event"] is None
    assert status.attributes["caller_number"] is None
    assert status.attributes["caller_name"] is None
    assert status.attributes["call_id"] is None
    assert status.attributes["local"] is None
    assert status.attributes["poll_count"] == 1

    ringing = hass.states.get(ringing_id)
    assert ringing.attributes["caller_number"] is None
    assert ringing.attributes["caller_name"] is None
    assert ringing.attributes["call_id"] is None

    coordinator = entry.runtime_data.coordinator
    coordinator.async_handle_call_event(
        "incoming",
        {
            "remote": "+491701234567",
            "display_remote": "Alice",
            "local": "100",
            "call_id": "c1",
        },
    )
    await hass.async_block_till_done()

    status = hass.states.get(status_id)
    assert status.attributes["last_event"] == "incoming"
    assert status.attributes["caller_number"] == "+491701234567"
    assert status.attributes["caller_name"] == "Alice"
    assert status.attributes["call_id"] == "c1"
    assert status.attributes["local"] == "100"
    assert status.attributes["poll_count"] == 1

    ringing = hass.states.get(ringing_id)
    assert ringing.state == "on"
    assert ringing.attributes["caller_number"] == "+491701234567"
    assert ringing.attributes["caller_name"] == "Alice"
    assert ringing.attributes["call_id"] == "c1"
