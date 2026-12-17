"""Home Assistant config, reauth, reconfigure and migration flow tests."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock

import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo
from pytest_homeassistant_custom_component.common import MockConfigEntry

import custom_components.yealink_t54w as integration
from custom_components.yealink_t54w import config_flow
from custom_components.yealink_t54w.const import (
    CONF_CONFIGURE_SYSLOG,
    CONF_ENABLE_CALL_CONTROL,
    CONF_ENABLE_HEADSET,
    CONF_ENABLE_RINGING,
    CONF_HOST,
    CONF_KNOWN_MACS,
    CONF_PASSWORD,
    CONF_SCAN_INTERVAL,
    CONF_SYSLOG_PORT,
    CONF_TLS_FINGERPRINT,
    CONF_USERNAME,
    CONF_VERIFY_TLS,
    CONF_WEBHOOK_ID,
    DOMAIN,
)

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")

DHCP_INFO = DhcpServiceInfo(
    ip="172.20.1.130", hostname="t54w", macaddress="805e0ce0fb73"
)


class FakeYealink:
    """Stands in for the phone client during validation."""

    instances: list["FakeYealink"] = []

    def __init__(self, host: str, username: str, password: str, **kwargs: Any) -> None:
        self.host = host
        self.username = username
        self.password = password
        self.kwargs = kwargs
        FakeYealink.instances.append(self)

    def login(self) -> None:
        return None

    def info(self, idlist: list[str]) -> dict[str, Any]:
        return {
            "wui.device.mac": "80:5E:0C:DE:42:1B",
            "wui.device.phoneName": "T54W",
        }


@pytest.fixture(autouse=True)
def fake_yealink(monkeypatch: pytest.MonkeyPatch) -> None:
    FakeYealink.instances = []
    monkeypatch.setattr(config_flow, "Yealink", FakeYealink)


def _base_form() -> dict[str, Any]:
    return {
        CONF_HOST: "https://192.0.2.10/",
        CONF_USERNAME: "admin",
        CONF_PASSWORD: "secret",
        CONF_VERIFY_TLS: False,
        CONF_TLS_FINGERPRINT: "",
        CONF_SCAN_INTERVAL: 30,
        CONF_ENABLE_CALL_CONTROL: True,
        CONF_ENABLE_HEADSET: True,
        CONF_SYSLOG_PORT: 5514,
        CONF_CONFIGURE_SYSLOG: True,
        CONF_ENABLE_RINGING: True,
    }


def _existing_entry(**overrides: Any) -> MockConfigEntry:
    data = {
        CONF_HOST: "172.20.1.130",
        CONF_USERNAME: "admin",
        CONF_PASSWORD: "secret",
        CONF_VERIFY_TLS: False,
        CONF_WEBHOOK_ID: "a" * 64,
    }
    data.update(overrides.pop("data", {}))
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Yealink T54W",
        version=2,
        unique_id="805e0cde421b",
        data=data,
        options={
            CONF_SCAN_INTERVAL: 30,
            CONF_ENABLE_RINGING: True,
        },
        **overrides,
    )
    return entry


async def test_manual_flow_creates_an_entry_with_webhook_id(
    hass: HomeAssistant,
) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.MENU

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "manual"}
    )
    assert result["type"] is FlowResultType.FORM

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], _base_form()
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_HOST] == "192.0.2.10"
    assert result["data"][CONF_VERIFY_TLS] is False
    assert len(result["data"][CONF_WEBHOOK_ID]) == 64
    assert result["options"][CONF_ENABLE_RINGING] is True
    assert FakeYealink.instances[0].host == "192.0.2.10"


async def test_manual_flow_rejects_an_invalid_fingerprint(
    hass: HomeAssistant,
) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "manual"}
    )
    form = _base_form()
    form[CONF_TLS_FINGERPRINT] = "not-a-fingerprint"

    result = await hass.config_entries.flow.async_configure(result["flow_id"], form)

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_fingerprint"}
    assert FakeYealink.instances == []


async def test_manual_flow_stores_a_normalised_fingerprint(
    hass: HomeAssistant,
) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "manual"}
    )
    form = _base_form()
    form[CONF_TLS_FINGERPRINT] = "AB:" * 31 + "AB"

    result = await hass.config_entries.flow.async_configure(result["flow_id"], form)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_TLS_FINGERPRINT] == "ab" * 32
    assert FakeYealink.instances[0].kwargs["cert_fingerprint"] == "ab" * 32


async def test_dhcp_flow_learns_a_second_interface_mac(hass: HomeAssistant) -> None:
    entry = _existing_entry()
    entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_DHCP},
        data=DHCP_INFO,
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert entry.data[CONF_KNOWN_MACS] == ["805e0ce0fb73"]


async def test_reauth_updates_the_password(hass: HomeAssistant) -> None:
    entry = _existing_entry()
    entry.add_to_hass(hass)
    reload = AsyncMock()
    hass.config_entries.async_reload = reload

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_REAUTH, "entry_id": entry.entry_id},
        data=entry.data,
    )
    assert result["type"] is FlowResultType.FORM

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PASSWORD: "new-secret"}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_PASSWORD] == "new-secret"
    reload.assert_awaited_once_with(entry.entry_id)


async def test_reconfigure_updates_host_credentials_and_fingerprint(
    hass: HomeAssistant,
) -> None:
    entry = _existing_entry()
    entry.add_to_hass(hass)
    reload = AsyncMock()
    hass.config_entries.async_reload = reload

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={
            "source": config_entries.SOURCE_RECONFIGURE,
            "entry_id": entry.entry_id,
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_HOST: "https://172.20.1.140/",
            CONF_USERNAME: "new-user",
            CONF_VERIFY_TLS: True,
            CONF_TLS_FINGERPRINT: "CD:" * 31 + "CD",
        },
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_HOST] == "172.20.1.140"
    assert entry.data[CONF_USERNAME] == "new-user"
    assert entry.data[CONF_PASSWORD] == "secret"
    assert entry.data[CONF_VERIFY_TLS] is True
    assert entry.data[CONF_TLS_FINGERPRINT] == "cd" * 32
    assert FakeYealink.instances[0].kwargs["verify_tls"] is True
    assert FakeYealink.instances[0].kwargs["cert_fingerprint"] == "cd" * 32
    reload.assert_awaited_once_with(entry.entry_id)


async def test_reconfigure_can_clear_the_fingerprint(hass: HomeAssistant) -> None:
    entry = _existing_entry(data={CONF_TLS_FINGERPRINT: "ab" * 32})
    entry.add_to_hass(hass)
    hass.config_entries.async_reload = AsyncMock()

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={
            "source": config_entries.SOURCE_RECONFIGURE,
            "entry_id": entry.entry_id,
        },
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_HOST: entry.data[CONF_HOST],
            CONF_USERNAME: entry.data[CONF_USERNAME],
            CONF_PASSWORD: "new-secret",
            CONF_VERIFY_TLS: False,
            CONF_TLS_FINGERPRINT: "",
        },
    )

    assert result["type"] is FlowResultType.ABORT
    assert CONF_TLS_FINGERPRINT not in entry.data
    assert entry.data[CONF_PASSWORD] == "new-secret"


async def test_migration_v1_adds_the_webhook_id_and_normalises_macs(
    hass: HomeAssistant,
) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Old phone",
        version=1,
        data={
            CONF_HOST: "172.20.1.130",
            CONF_KNOWN_MACS: ["80-5E-0C-E0-FB-73", "junk"],
        },
    )
    entry.add_to_hass(hass)

    assert await integration.async_migrate_entry(hass, entry) is True

    assert entry.version == 2
    assert entry.data[CONF_KNOWN_MACS] == ["805e0ce0fb73"]
    assert len(entry.data[CONF_WEBHOOK_ID]) == 64


async def test_migration_refuses_a_future_version(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, title="Future", version=99, data={})
    entry.add_to_hass(hass)

    assert await integration.async_migrate_entry(hass, entry) is False
