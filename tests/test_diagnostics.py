"""Tests for the config-entry diagnostics."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any

from component_loader import load_module

diagnostics = load_module("diagnostics")
model = load_module("model")


def _snapshot(**overrides: Any) -> Any:
    values: dict[str, Any] = {
        "talking": False,
        "ringing": False,
        "call_state": "idle",
        "phone": {"name": "Desk", "mac": "80:5E:C0:00:00:01"},
        "accounts": [{"id": "1", "registered": True}],
        "wifi": {"connected": False},
        "headset": None,
        "last_call": {"number": "100"},
        "last_call_event": None,
        "call_log": [{"number": "100"}],
        "polled_at": datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc),
        "poll_count": 3,
    }
    values.update(overrides)
    return model.PhoneData(**values)


def test_redact_hides_the_password_without_touching_the_input() -> None:
    data = {"host": "phone", "username": "admin", "password": "secret"}

    redacted = diagnostics.redact(data)

    assert redacted == {
        "host": "phone",
        "username": "admin",
        "password": "**REDACTED**",
    }
    assert data["password"] == "secret"


def test_snapshot_serialises_the_timestamp_and_copies_dicts() -> None:
    data = _snapshot()

    result = diagnostics.snapshot(data)

    assert result is not None
    assert result["polled_at"] == "2026-12-13T12:00:00+00:00"
    assert result["poll_count"] == 3
    assert result["ringing"] is False
    assert result["phone"] == data.phone
    assert result["phone"] is not data.phone
    assert result["last_call"] == {"number": "100"}
    assert result["call_log"] == [{"number": "100"}]
    assert result["call_log"][0] is not data.call_log[0]
    assert result["last_call_event"] is None


def test_snapshot_copies_the_last_call_event() -> None:
    data = _snapshot(last_call_event={"type": "incoming", "number": "100"})

    result = diagnostics.snapshot(data)

    assert result is not None
    assert result["last_call_event"] == {"type": "incoming", "number": "100"}
    assert result["last_call_event"] is not data.last_call_event


def test_snapshot_returns_none_without_data() -> None:
    assert diagnostics.snapshot(None) is None


def test_diagnostics_redacts_the_entry_and_includes_the_snapshot() -> None:
    entry = SimpleNamespace(
        entry_id="abc",
        title="Desk phone",
        data={"host": "phone", "password": "secret"},
        options={"scan_interval": 30, "password": "still-secret"},
    )
    coordinator = SimpleNamespace(last_update_success=True, data=_snapshot())
    entry.runtime_data = SimpleNamespace(coordinator=coordinator)
    hass = SimpleNamespace(data={})

    result = asyncio.run(diagnostics.async_get_config_entry_diagnostics(hass, entry))

    assert result["entry"]["title"] == "Desk phone"
    assert result["entry"]["data"]["password"] == "**REDACTED**"
    assert result["entry"]["options"]["password"] == "**REDACTED**"
    assert result["coordinator"]["last_update_success"] is True
    assert result["coordinator"]["snapshot"]["poll_count"] == 3


def test_diagnostics_handles_a_missing_runtime() -> None:
    entry = SimpleNamespace(
        entry_id="abc", title="Desk phone", data={}, options={}, runtime_data=None
    )
    hass = SimpleNamespace(data={})

    result = asyncio.run(diagnostics.async_get_config_entry_diagnostics(hass, entry))

    assert result["coordinator"] == {
        "last_update_success": None,
        "snapshot": None,
    }
