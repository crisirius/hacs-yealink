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
        self.fail_forward_read: Exception | None = None
        self.ignore_writes = False
        self.forward_config: dict[str, str] = {
            "ForwardMode": "0",
            "DndMode": "0",
        }
        self.config_reads: list[tuple[list[str], str | None]] = []
        self.config_writes: list[tuple[dict[str, str], str | None]] = []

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

    def read_config(
        self, names: list[str], page: str | None = None
    ) -> dict[str, str]:
        self.config_reads.append((list(names), page))
        if self.fail_forward_read is not None and page == "FeaturesForward":
            exc = self.fail_forward_read
            self.fail_forward_read = None
            raise exc
        return {name: self.forward_config.get(name, "") for name in names}

    def write_config(
        self, values: dict[str, str], page: str | None = None
    ) -> dict[str, Any]:
        self.config_writes.append((dict(values), page))
        if not self.ignore_writes:
            self.forward_config.update(
                {key: str(value) for key, value in values.items()}
            )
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


async def test_forward_config_is_read_into_the_snapshot(
    hass: HomeAssistant,
) -> None:
    client = FakeClient()
    client.account_info = lambda: [  # type: ignore[method-assign]
        {"id": "1", "label": "Office", "userName": "100"},
        {"id": "2", "label": "Spare", "userName": "101"},
    ]
    client.account_status = lambda: {"1": "2", "2": "0"}  # type: ignore[method-assign]
    client.forward_config.update(
        {
            "AlwaysForwardSwitch": "1",
            "AlwaysForwardTarget": "+49123",
            "DndStatus": "1",
        }
    )
    coordinator = _coordinator(hass, client)

    data = await coordinator._async_update_data()

    assert any(page == "FeaturesForward" for _, page in client.config_reads)
    assert data.forwards["1"]["active"] is True
    assert data.forwards["2"]["active"] is False
    assert data.forwards["1"]["forward_mode"] == "phone"
    assert data.forwards["1"]["always"] == {
        "enabled": True,
        "target": "+49123",
    }
    assert data.forwards["1"]["dnd"] is True


async def test_poll_reads_custom_account_fields_in_custom_mode(
    hass: HomeAssistant,
) -> None:
    client = FakeClient()
    client.forward_config.update(
        {
            "ForwardMode": "1",
            "DndMode": "1",
            "AccountAlwaysForwardSwitch.1": "1",
            "AccountAlwaysForwardTarget.1": "+49555",
            "AccountDndStatus.1": "1",
        }
    )
    coordinator = _coordinator(hass, client)

    data = await coordinator._async_update_data()

    read_fields = [name for names, _ in client.config_reads for name in names]
    assert "AccountAlwaysForwardSwitch.1" in read_fields
    assert "AccountDndStatus.1" in read_fields
    assert data.forwards["1"]["always"] == {
        "enabled": True,
        "target": "+49555",
    }
    assert data.forwards["1"]["dnd"] is True
    assert data.forwards["1"]["forward_mode"] == "custom"


async def test_forward_read_failure_keeps_previous_values(
    hass: HomeAssistant,
) -> None:
    client = FakeClient()
    client.forward_config.update(
        {"AlwaysForwardSwitch": "1", "AlwaysForwardTarget": "+49123"}
    )
    coordinator = _coordinator(hass, client)
    coordinator.data = await coordinator._async_update_data()
    client.fail_forward_read = YealinkError("config read failed")

    data = await coordinator._async_update_data()

    assert data.forwards["1"]["always"] == {
        "enabled": True,
        "target": "+49123",
    }


async def test_set_dnd_in_phone_mode_writes_and_updates_snapshot(
    hass: HomeAssistant,
) -> None:
    client = FakeClient()
    coordinator = _coordinator(hass, client)
    coordinator.data = await coordinator._async_update_data()

    await coordinator.async_set_dnd("1", True)

    assert client.config_writes == [({"DndStatus": "1"}, "FeaturesForward")]
    assert client.forward_config["DndMode"] == "0"
    assert coordinator.data is not None
    assert coordinator.data.forwards["1"]["dnd"] is True


async def test_set_dnd_in_custom_mode_uses_account_field(
    hass: HomeAssistant,
) -> None:
    client = FakeClient()
    client.forward_config["DndMode"] = "1"
    coordinator = _coordinator(hass, client)
    coordinator.data = await coordinator._async_update_data()

    await coordinator.async_set_dnd("1", False)

    assert client.config_writes == [({"AccountDndStatus.1": "0"}, "FeaturesForward")]
    assert coordinator.data is not None
    assert coordinator.data.forwards["1"]["dnd"] is False


async def test_set_call_forward_writes_target_and_delay(
    hass: HomeAssistant,
) -> None:
    client = FakeClient()
    coordinator = _coordinator(hass, client)
    coordinator.data = await coordinator._async_update_data()

    await coordinator.async_set_call_forward(
        "1", "no_answer", enabled=True, target="200", delay=24
    )

    assert client.config_writes == [
        (
            {
                "NoAnswerForwardSwitch": "1",
                "NoAnswerForwardTarget": "200",
                "NoAnswerForwardDelayTime": "24",
            },
            "FeaturesForward",
        )
    ]
    assert client.forward_config["ForwardMode"] == "0"
    assert coordinator.data is not None
    assert coordinator.data.forwards["1"]["no_answer"] == {
        "enabled": True,
        "target": "200",
        "delay": 24,
    }


async def test_set_call_forward_rejects_delay_for_other_modes(
    hass: HomeAssistant,
) -> None:
    client = FakeClient()
    coordinator = _coordinator(hass, client)
    coordinator.data = await coordinator._async_update_data()

    with pytest.raises(YealinkError, match="no_answer"):
        await coordinator.async_set_call_forward(
            "1", "always", enabled=True, target="200", delay=10
        )

    assert client.config_writes == []


async def test_set_call_forward_enable_requires_a_target(
    hass: HomeAssistant,
) -> None:
    client = FakeClient()
    coordinator = _coordinator(hass, client)
    coordinator.data = await coordinator._async_update_data()

    with pytest.raises(YealinkError, match="target"):
        await coordinator.async_set_call_forward("1", "busy", enabled=True)

    assert client.config_writes == []


async def test_set_dnd_rejects_an_inactive_account(
    hass: HomeAssistant,
) -> None:
    client = FakeClient()
    client.account_status = lambda: {"1": "0"}  # type: ignore[method-assign]
    coordinator = _coordinator(hass, client)
    coordinator.data = await coordinator._async_update_data()

    with pytest.raises(YealinkError, match="not active"):
        await coordinator.async_set_dnd("1", True)

    assert client.config_writes == []


async def test_write_readback_mismatch_raises(
    hass: HomeAssistant,
) -> None:
    client = FakeClient()
    client.ignore_writes = True
    coordinator = _coordinator(hass, client)
    coordinator.data = await coordinator._async_update_data()

    with pytest.raises(YealinkError, match="did not apply"):
        await coordinator.async_set_dnd("1", True)


async def test_temporary_unregister_keeps_custom_forward_values(
    hass: HomeAssistant,
) -> None:
    client = FakeClient()
    client.forward_config.update(
        {
            "ForwardMode": "1",
            "DndMode": "1",
            "AccountAlwaysForwardSwitch.1": "1",
            "AccountAlwaysForwardTarget.1": "+49123",
            "AccountDndStatus.1": "1",
        }
    )
    coordinator = _coordinator(hass, client)
    coordinator.data = await coordinator._async_update_data()
    assert coordinator.data.forwards["1"]["always"] == {
        "enabled": True,
        "target": "+49123",
    }

    client.account_status = lambda: {"1": "0"}  # type: ignore[method-assign]
    coordinator.data = await coordinator._async_update_data()

    assert coordinator.data.forwards["1"]["active"] is False
    assert coordinator.data.forwards["1"]["always"] == {
        "enabled": True,
        "target": "+49123",
    }
    assert coordinator.data.forwards["1"]["dnd"] is True


async def test_dnd_write_succeeds_when_post_write_refresh_fails(
    hass: HomeAssistant,
) -> None:
    client = FakeClient()
    coordinator = _coordinator(hass, client)
    coordinator.data = await coordinator._async_update_data()
    original_write = client.write_config
    original_read = client.read_config
    read_calls = {"n": 0}

    def read_after_write(
        names: list[str], page: str | None = None
    ) -> dict[str, str]:
        read_calls["n"] += 1
        if read_calls["n"] == 2:
            raise YealinkError("refresh failed")
        return original_read(names, page)

    def write_wrapper(
        values: dict[str, str], page: str | None = None
    ) -> dict[str, Any]:
        result = original_write(values, page)
        client.read_config = read_after_write  # type: ignore[method-assign]
        return result

    client.write_config = write_wrapper  # type: ignore[method-assign]

    await coordinator.async_set_dnd("1", True)

    assert coordinator.data is not None
    assert coordinator.data.forwards["1"]["dnd"] is True


async def test_forward_write_succeeds_when_post_write_refresh_fails(
    hass: HomeAssistant,
) -> None:
    client = FakeClient()
    coordinator = _coordinator(hass, client)
    coordinator.data = await coordinator._async_update_data()
    original_write = client.write_config
    original_read = client.read_config
    read_calls = {"n": 0}

    def read_after_write(
        names: list[str], page: str | None = None
    ) -> dict[str, str]:
        read_calls["n"] += 1
        if read_calls["n"] == 2:
            raise YealinkError("refresh failed")
        return original_read(names, page)

    def write_wrapper(
        values: dict[str, str], page: str | None = None
    ) -> dict[str, Any]:
        result = original_write(values, page)
        client.read_config = read_after_write  # type: ignore[method-assign]
        return result

    client.write_config = write_wrapper  # type: ignore[method-assign]

    await coordinator.async_set_call_forward(
        "1", "busy", enabled=True, target="201"
    )

    assert coordinator.data is not None
    assert coordinator.data.forwards["1"]["busy"] == {
        "enabled": True,
        "target": "201",
    }
