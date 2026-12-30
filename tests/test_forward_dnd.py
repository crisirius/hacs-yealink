"""Per-account call-forward and DND entity tests."""

from __future__ import annotations

from typing import Any

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

import custom_components.yealink_t54w as integration
from custom_components.yealink_t54w.const import (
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
        self.current: dict[str, str] = {
            "AUIncomingCall": "old-url",
            "ForwardMode": "0",
            "DndMode": "0",
        }
        self.writes: list[tuple[dict[str, str], str | None]] = []
        self.statuses: dict[str, Any] = {"1": "2", "2": "0"}

    def login(self) -> None:
        return None

    def info(self, idlist: list[str]) -> dict[str, Any]:
        return {
            "wui.device.phoneName": "T54W",
            "wui.device.firmware": "96.87.0.28",
            "wui.device.mac": "80:5E:0C:DE:42:1B",
            "wui.device.bTalking": "0",
        }

    def account_status(self) -> dict[str, Any]:
        return self.statuses

    def account_info(self) -> list[dict[str, Any]]:
        return [
            {"id": "1", "label": "Office", "userName": "100"},
            {"id": "2", "label": "Spare", "userName": "101"},
        ]

    def wifi_status(self) -> dict[str, Any]:
        return {}

    def calllog(self) -> dict[str, Any]:
        return {"calls": []}

    def dongle_status(self) -> dict[str, Any]:
        return {}

    def ensure_action_uri_ip(self, ip: str) -> bool:
        return False

    def remove_action_uri_ip(self, ip: str) -> bool:
        return False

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
            CONF_ENABLE_CALL_CONTROL: False,
            CONF_ENABLE_HEADSET: False,
            CONF_ENABLE_RINGING: True,
        },
    )
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry, phone


def _forward_writes(phone: FakePhone) -> list[dict[str, str]]:
    return [values for values, page in phone.writes if page == "FeaturesForward"]


def _entity_id(
    hass: HomeAssistant, domain: str, entry: MockConfigEntry, key: str
) -> str | None:
    return er.async_get(hass).async_get_entity_id(
        domain, DOMAIN, f"{entry.entry_id}_{key}"
    )


async def test_only_active_accounts_get_forward_entities(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    entry, phone = await _setup_phone(hass, monkeypatch)
    registry = er.async_get(hass)

    assert _entity_id(hass, "switch", entry, "account_1_dnd") is not None
    assert _entity_id(hass, "switch", entry, "account_1_forward_always") is not None
    assert (
        _entity_id(hass, "text", entry, "account_1_forward_always_target")
        is not None
    )
    assert (
        _entity_id(hass, "number", entry, "account_1_forward_no_answer_delay")
        is not None
    )
    assert _entity_id(hass, "switch", entry, "account_2_dnd") is None
    assert _entity_id(hass, "text", entry, "account_2_forward_always_target") is None
    assert (
        _entity_id(hass, "number", entry, "account_2_forward_no_answer_delay")
        is None
    )

    phone.statuses = {"1": "2", "2": "2"}
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()

    assert _entity_id(hass, "switch", entry, "account_2_dnd") is not None
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    accounts = [
        e
        for e in registry.entities.values()
        if e.unique_id == f"{entry.entry_id}_account_2_dnd"
    ]
    assert len(accounts) == 1


async def test_dnd_switch_writes_phone_config_and_updates_state(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    entry, phone = await _setup_phone(hass, monkeypatch)
    entity_id = _entity_id(hass, "switch", entry, "account_1_dnd")
    assert entity_id is not None
    assert hass.states.get(entity_id).state == "off"

    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": entity_id}, blocking=True
    )
    await hass.async_block_till_done()

    assert _forward_writes(phone) == [{"DndStatus": "1"}]
    assert hass.states.get(entity_id).state == "on"
    assert hass.states.get(entity_id).attributes["mode"] == "phone"

    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": entity_id}, blocking=True
    )
    await hass.async_block_till_done()

    assert _forward_writes(phone)[-1] == {"DndStatus": "0"}
    assert hass.states.get(entity_id).state == "off"


async def test_forward_switch_text_and_number_entities(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    entry, phone = await _setup_phone(hass, monkeypatch)
    switch_id = _entity_id(hass, "switch", entry, "account_1_forward_busy")
    text_id = _entity_id(hass, "text", entry, "account_1_forward_busy_target")
    number_id = _entity_id(
        hass, "number", entry, "account_1_forward_no_answer_delay"
    )
    no_answer_id = _entity_id(
        hass, "switch", entry, "account_1_forward_no_answer"
    )
    assert switch_id is not None
    assert text_id is not None
    assert number_id is not None
    assert no_answer_id is not None

    await hass.services.async_call(
        "text",
        "set_value",
        {"entity_id": text_id, "value": "201"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert _forward_writes(phone)[-1] == {"BusyForwardTarget": "201"}
    assert hass.states.get(text_id).state == "201"

    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": number_id, "value": 30},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert _forward_writes(phone)[-1] == {"NoAnswerForwardDelayTime": "30"}
    assert float(hass.states.get(number_id).state) == 30

    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": switch_id}, blocking=True
    )
    await hass.async_block_till_done()
    assert _forward_writes(phone)[-1] == {"BusyForwardSwitch": "1"}
    state = hass.states.get(switch_id)
    assert state.state == "on"
    assert state.attributes["mode"] == "phone"
    assert state.attributes["target"] == "201"

    no_answer_state = hass.states.get(no_answer_id)
    assert no_answer_state.attributes["delay"] == 30


async def test_forward_switch_requires_target(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    entry, phone = await _setup_phone(hass, monkeypatch)
    switch_id = _entity_id(hass, "switch", entry, "account_1_forward_busy")
    assert switch_id is not None

    with pytest.raises(HomeAssistantError, match="target"):
        await hass.services.async_call(
            "switch", "turn_on", {"entity_id": switch_id}, blocking=True
        )

    assert _forward_writes(phone) == []
