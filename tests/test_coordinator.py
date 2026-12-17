"""Coordinator tests with a fake phone client."""

from __future__ import annotations

import time
from typing import Any

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import UpdateFailed
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.yealink_t54w.api import YealinkError
from custom_components.yealink_t54w.const import DOMAIN
from custom_components.yealink_t54w.coordinator import YealinkCoordinator


class FakeClient:
    host = "192.0.2.10"

    def __init__(self) -> None:
        self.login_calls = 0
        self.info_calls = 0
        self.fail_next_info: Exception | None = None
        self.fail_account_status: Exception | None = None
        self.fail_login: Exception | None = None

    def login(self) -> None:
        self.login_calls += 1
        if self.fail_login is not None:
            raise self.fail_login

    def info(self, idlist: list[str]) -> dict[str, Any]:
        self.info_calls += 1
        if self.fail_next_info is not None:
            exc = self.fail_next_info
            self.fail_next_info = None
            raise exc
        return {
            "wui.device.phoneName": "T54W",
            "wui.device.firmware": "96.87.0.28",
            "wui.device.mac": "80:5E:0C:DE:42:1B",
            "wui.device.bTalking": "0",
        }

    def account_status(self) -> dict[str, Any]:
        if self.fail_account_status is not None:
            raise self.fail_account_status
        return {"1": "2"}

    def account_info(self) -> list[dict[str, Any]]:
        return [
            {
                "id": "1",
                "label": "Office",
                "userName": "100",
                "sipServer": "sip.example.com",
            }
        ]

    def wifi_status(self) -> dict[str, Any]:
        return {"constatus": "1", "ssid": "LAN", "signal": "4"}

    def calllog(self) -> dict[str, Any]:
        return {"calls": [{"type": "3", "remote_name": "100"}]}

    def dongle_status(self) -> dict[str, Any]:
        return {}


def _coordinator(hass: HomeAssistant, client: FakeClient) -> YealinkCoordinator:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Desk phone",
        options={"scan_interval": 30},
    )
    entry.add_to_hass(hass)
    return YealinkCoordinator(hass, entry, client, None)  # type: ignore[arg-type]


async def test_update_builds_the_phone_snapshot(hass: HomeAssistant) -> None:
    client = FakeClient()
    coordinator = _coordinator(hass, client)

    data = await coordinator._async_update_data()

    assert data.phone["name"] == "T54W"
    assert data.phone["firmware"] == "96.87.0.28"
    assert data.accounts[0]["status_text"] == "Registered"
    assert data.wifi["ssid"] == "LAN"
    assert data.last_call is not None
    assert data.last_call["number"] == "100"
    assert data.call_log == [data.last_call]
    assert data.call_state == "idle"
    assert data.ringing is False
    assert data.poll_count == 1


async def test_optional_request_failure_does_not_fail_the_poll(
    hass: HomeAssistant,
) -> None:
    client = FakeClient()
    client.fail_account_status = YealinkError(
        "GET /api/account/status failed: HTTP 500"
    )
    coordinator = _coordinator(hass, client)

    data = await coordinator._async_update_data()

    assert data.accounts[0]["status"] == "0"
    assert data.poll_count == 1


async def test_auth_error_triggers_one_relogin(hass: HomeAssistant) -> None:
    client = FakeClient()
    client.fail_next_info = YealinkError(
        "GET /api/common/info failed: HTTP 401"
    )
    coordinator = _coordinator(hass, client)

    data = await coordinator._async_update_data()

    assert client.login_calls == 1
    assert client.info_calls == 2
    assert data.phone["name"] == "T54W"


async def test_auth_error_in_optional_request_triggers_relogin(
    hass: HomeAssistant,
) -> None:
    client = FakeClient()
    client.fail_account_status = YealinkError(
        "GET /api/account/status failed: HTTP 401"
    )
    calls = 0
    original_status = client.account_status

    def status() -> dict[str, Any]:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise YealinkError("GET /api/account/status failed: HTTP 401")
        return original_status()

    client.account_status = status  # type: ignore[method-assign]
    client.fail_account_status = None
    coordinator = _coordinator(hass, client)

    data = await coordinator._async_update_data()

    assert client.login_calls == 1
    assert data.accounts[0]["status_text"] == "Registered"


async def test_wrong_password_raises_auth_failed(hass: HomeAssistant) -> None:
    client = FakeClient()
    client.fail_next_info = YealinkError("GET /api/common/info failed: HTTP 401")
    client.fail_login = YealinkError("failed", error={"msg": "Wrong password"})
    coordinator = _coordinator(hass, client)

    with pytest.raises(ConfigEntryAuthFailed):
        await coordinator._async_update_data()


async def test_phone_errors_become_update_failed(hass: HomeAssistant) -> None:
    client = FakeClient()
    client.fail_next_info = YealinkError("GET /api/common/info failed: HTTP 500")
    coordinator = _coordinator(hass, client)

    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()


async def test_handle_call_event_stores_caller_and_notifies_listener(
    hass: HomeAssistant,
) -> None:
    client = FakeClient()
    coordinator = _coordinator(hass, client)
    coordinator.data = await coordinator._async_update_data()
    seen: list[dict[str, Any]] = []
    remove = coordinator.async_add_call_event_listener(seen.append)

    coordinator.async_handle_call_event(
        "incoming",
        {
            "remote": "+49123",
            "display_remote": "Alice",
            "local": "100",
            "call_id": "c1",
        },
    )

    assert coordinator.data.ringing is True
    assert coordinator.data.call_state == "ringing"
    assert coordinator.data.last_call_event["type"] == "incoming"
    assert coordinator.data.last_call_event["number"] == "+49123"
    assert coordinator.data.last_call_event["name"] == "Alice"
    assert seen[0]["type"] == "incoming"
    remove()


async def test_terminated_event_clears_ringing_but_keeps_last_caller(
    hass: HomeAssistant,
) -> None:
    client = FakeClient()
    coordinator = _coordinator(hass, client)
    coordinator.data = await coordinator._async_update_data()
    coordinator.async_handle_call_event("incoming", {"remote": "+49123"})
    coordinator.async_handle_call_event("terminated", {"remote": "+49123"})

    assert coordinator.data.ringing is False
    assert coordinator.data.call_state == "idle"
    assert coordinator.data.last_call_event["type"] == "terminated"
    assert coordinator.data.last_call_event["number"] == "+49123"


async def test_unsubscribe_stops_listener_notifications(hass: HomeAssistant) -> None:
    client = FakeClient()
    coordinator = _coordinator(hass, client)
    coordinator.data = await coordinator._async_update_data()
    seen: list[dict[str, Any]] = []
    remove = coordinator.async_add_call_event_listener(seen.append)
    remove()

    coordinator.async_handle_call_event("incoming", {"remote": "+49123"})

    assert seen == []


async def test_unknown_event_is_ignored(hass: HomeAssistant) -> None:
    client = FakeClient()
    coordinator = _coordinator(hass, client)
    coordinator.data = await coordinator._async_update_data()
    seen: list[dict[str, Any]] = []
    coordinator.async_add_call_event_listener(seen.append)

    coordinator.async_handle_call_event("nonsense", {"remote": "+49123"})

    assert coordinator.data.ringing is False
    assert coordinator.data.call_state == "idle"
    assert coordinator.data.last_call_event is None
    assert seen == []


async def test_last_call_event_survives_a_poll(hass: HomeAssistant) -> None:
    client = FakeClient()
    coordinator = _coordinator(hass, client)
    coordinator.data = await coordinator._async_update_data()
    coordinator.async_handle_call_event("incoming", {"remote": "+49123"})
    coordinator.async_handle_call_event("terminated", {"remote": "+49123"})

    data = await coordinator._async_update_data()

    assert data.ringing is False
    assert data.call_state == "idle"
    event = data.last_call_event
    assert event is not None
    assert event["type"] == "terminated"
    assert event["number"] == "+49123"


async def test_event_before_the_first_poll_survives_that_poll(
    hass: HomeAssistant,
) -> None:
    client = FakeClient()
    coordinator = _coordinator(hass, client)
    coordinator.async_handle_call_event("incoming", {"remote": "+49123"})

    data = await coordinator._async_update_data()

    event = data.last_call_event
    assert event is not None
    assert event["type"] == "incoming"
    assert event["number"] == "+49123"


async def test_ringing_event_updates_the_snapshot_immediately(
    hass: HomeAssistant,
) -> None:
    client = FakeClient()
    coordinator = _coordinator(hass, client)
    coordinator.data = await coordinator._async_update_data()

    coordinator.async_handle_call_event("incoming")

    assert coordinator.data is not None
    assert coordinator.data.ringing is True
    assert coordinator.data.call_state == "ringing"

    coordinator.async_handle_call_event("missed")

    assert coordinator.data.ringing is False
    assert coordinator.data.call_state == "idle"


async def test_stale_ringing_state_expires_on_the_next_poll(
    hass: HomeAssistant,
) -> None:
    client = FakeClient()
    coordinator = _coordinator(hass, client)
    await coordinator._async_update_data()
    coordinator._ringing_since = time.time() - 600

    data = await coordinator._async_update_data()

    assert data.ringing is False
    assert data.call_state == "idle"
