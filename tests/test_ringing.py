"""Tests for the Action URL ringing push and its phone provisioning."""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

import custom_components.yealink_t54w as integration
from custom_components.yealink_t54w.const import ACTION_URL_EVENTS, DOMAIN
from custom_components.yealink_t54w.coordinator import YealinkCoordinator
from custom_components.yealink_t54w.model import PhoneData


class FakeConfigClient:
    def __init__(self, current: dict[str, str] | None = None) -> None:
        self.current = current or {}
        self.writes: list[tuple[dict[str, str], str | None]] = []
        self.reads: list[tuple[list[str], str | None]] = []

    def read_config(self, names: list[str], page: str | None = None) -> dict[str, str]:
        self.reads.append((names, page))
        return {name: self.current.get(name, "") for name in names}

    def write_config(
        self, values: dict[str, str], page: str | None = None
    ) -> dict[str, Any]:
        self.writes.append((values, page))
        self.current.update(values)
        return {}


def _wanted(
    base: str = "http://192.0.2.5:8123", webhook_id: str = "abc"
) -> dict[str, str]:
    return {
        key: (
            f"{base}/api/webhook/{webhook_id}"
            f"?event={event}&remote=$remote&display_remote=$display_remote"
            f"&local=$local&call_id=$call_id"
        )
        for key, event in ACTION_URL_EVENTS.items()
    }


def test_action_urls_are_written_and_previous_values_returned() -> None:
    client = FakeConfigClient({"AUIncomingCall": "old-url"})

    previous = integration._configure_phone_action_urls(
        client, "http://192.0.2.5:8123", "abc"  # type: ignore[arg-type]
    )

    assert previous is not None
    assert previous["AUIncomingCall"] == "old-url"
    assert previous["AUCallOut"] == ""
    assert len(client.writes) == 1
    values, page = client.writes[0]
    assert page == "FeaturesActionUrl"
    assert values == _wanted()
    assert "remote=$remote" in values["AUIncomingCall"]
    assert "display_remote=$display_remote" in values["AUIncomingCall"]
    assert "local=$local" in values["AUIncomingCall"]
    assert "call_id=$call_id" in values["AUIncomingCall"]
    assert client.reads == [(list(ACTION_URL_EVENTS), "FeaturesActionUrl")]


def test_action_urls_already_set_are_left_alone() -> None:
    client = FakeConfigClient(_wanted())

    previous = integration._configure_phone_action_urls(
        client, "http://192.0.2.5:8123", "abc"  # type: ignore[arg-type]
    )

    assert previous is None
    assert client.writes == []


def test_restoring_action_urls_writes_the_previous_values() -> None:
    client = FakeConfigClient()
    previous = {"AUIncomingCall": "", "AUCallOut": "old"}

    integration._restore_phone_action_urls(client, previous)  # type: ignore[arg-type]

    assert client.writes == [(previous, "FeaturesActionUrl")]


def _coordinator(hass: HomeAssistant, entry: MockConfigEntry) -> YealinkCoordinator:
    entry.add_to_hass(hass)
    return YealinkCoordinator(hass, entry, None, None)  # type: ignore[arg-type]


def _request(
    remote: str,
    event: str = "incoming",
    user_agent: str | None = None,
    query: dict[str, str] | None = None,
) -> Any:
    headers = {"User-Agent": user_agent} if user_agent else {}
    return SimpleNamespace(
        remote=remote,
        headers=headers,
        query={"event": event, **(query or {})},
    )


async def test_webhook_handler_accepts_the_configured_phone_ip(
    hass: HomeAssistant,
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, title="Desk")
    coordinator = _coordinator(hass, entry)
    handler = integration._make_ringing_handler(
        entry, coordinator, "172.20.1.130", {"805e0cde421b"}
    )

    response = await handler(
        hass, "webhook", _request("172.20.1.130")
    )

    assert response.status == 200
    assert coordinator._ringing_since is not None


async def test_webhook_handler_accepts_a_known_mac_after_an_ip_change(
    hass: HomeAssistant,
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, title="Desk")
    coordinator = _coordinator(hass, entry)
    handler = integration._make_ringing_handler(
        entry, coordinator, "172.20.1.130", {"805e0cde421b"}
    )
    agent = "Yealink SIP-T54W 96.87.0.28 80:5E:0C:DE:42:1B"

    response = await handler(
        hass, "webhook", _request("172.20.1.140", user_agent=agent)
    )

    assert response.status == 200
    assert coordinator._ringing_since is not None


async def test_webhook_handler_forwards_caller_details_to_the_coordinator(
    hass: HomeAssistant,
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, title="Desk")
    coordinator = _coordinator(hass, entry)
    coordinator.data = PhoneData(
        talking=False,
        ringing=False,
        call_state="Idle",
        phone={},
        accounts=[],
        wifi={},
        headset=None,
        last_call=None,
        call_log=[],
        polled_at=datetime.now(timezone.utc),
        poll_count=0,
    )
    handler = integration._make_ringing_handler(
        entry, coordinator, "172.20.1.130", {"805e0cde421b"}
    )

    response = await handler(
        hass,
        "webhook",
        _request(
            "172.20.1.130",
            query={
                "remote": "+491701234567",
                "display_remote": "Alice",
                "local": "201",
                "call_id": "42",
            },
        ),
    )

    assert response.status == 200
    event = coordinator.data.last_call_event
    assert event is not None
    assert event["type"] == "incoming"
    assert event["number"] == "+491701234567"
    assert event["name"] == "Alice"
    assert event["local"] == "201"
    assert event["call_id"] == "42"


async def test_webhook_handler_rejects_an_unknown_source(
    hass: HomeAssistant,
) -> None:
    entry = MockConfigEntry(domain=DOMAIN, title="Desk")
    coordinator = _coordinator(hass, entry)
    handler = integration._make_ringing_handler(
        entry, coordinator, "172.20.1.130", {"805e0cde421b"}
    )

    response = await handler(hass, "webhook", _request("172.20.1.99"))

    assert response.status == 200
    assert coordinator._ringing_since is None
