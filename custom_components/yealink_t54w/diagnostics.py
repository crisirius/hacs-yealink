"""Diagnostics support for the Yealink T5x integration.

The module intentionally imports Home Assistant only for type checking, so the
redaction and snapshot helpers stay testable without the framework.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from .const import CONF_PASSWORD
from .model import PhoneData

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

_REDACTED = "**REDACTED**"


def redact(data: Mapping[str, Any]) -> dict[str, Any]:
    """Return a copy with the password field replaced."""
    return {
        key: _REDACTED if key == CONF_PASSWORD else value
        for key, value in data.items()
    }


def snapshot(data: PhoneData | None) -> dict[str, Any] | None:
    """Return a JSON-serialisable copy of the coordinator snapshot."""
    if data is None:
        return None
    return {
        "talking": data.talking,
        "ringing": data.ringing,
        "call_state": data.call_state,
        "phone": dict(data.phone),
        "accounts": [dict(account) for account in data.accounts],
        "wifi": dict(data.wifi),
        "headset": dict(data.headset) if data.headset else None,
        "last_call": dict(data.last_call) if data.last_call else None,
        "last_call_event": (
            dict(data.last_call_event) if data.last_call_event else None
        ),
        "call_log": [dict(call) for call in data.call_log],
        "polled_at": data.polled_at.isoformat(),
        "poll_count": data.poll_count,
    }


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Return redacted diagnostics for one phone entry."""
    runtime = getattr(entry, "runtime_data", None)
    coordinator = getattr(runtime, "coordinator", None)
    data = coordinator.data if coordinator is not None else None
    return {
        "entry": {
            "title": entry.title,
            "data": redact(entry.data),
            "options": redact(entry.options),
        },
        "coordinator": {
            "last_update_success": (
                coordinator.last_update_success if coordinator is not None else None
            ),
            "snapshot": snapshot(data),
        },
    }
