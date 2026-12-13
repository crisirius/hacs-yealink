"""Pure translation of raw phone responses into the coordinator snapshot.

The functions here use the standard library only, so they can be tested
without Home Assistant.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from .const import CALL_TYPES, as_int, trans_account_status


@dataclass
class PhoneData:
    """Snapshot of the phone state."""

    online: bool
    talking: bool
    call_state: str
    phone: dict[str, Any]
    accounts: list[dict[str, Any]]
    wifi: dict[str, Any]
    headset: dict[str, Any] | None
    last_call: dict[str, Any] | None
    polled_at: datetime
    poll_count: int


def parse_call(call: dict[str, Any]) -> dict[str, Any]:
    """Map one call-log entry; the API's remote_name is the number."""
    number = call.get("remote_name") or ""
    return {
        "direction": CALL_TYPES.get(str(call.get("type")), "Unknown"),
        "name": call.get("remote_display") or number,
        "number": number,
        "time": call.get("datetime") or "",
        "duration": call.get("duration") or "",
        "local": call.get("local_name") or "",
        "local_server": call.get("local_server") or "",
    }


def map_accounts(
    accounts: list[dict[str, Any]], statuses: dict[str, Any]
) -> list[dict[str, Any]]:
    """Merge the account list with the live registration statuses."""
    mapped: list[dict[str, Any]] = []
    for account in accounts:
        if not account.get("userName"):
            continue
        status = statuses.get(str(account.get("id")), account.get("status", "0"))
        text = trans_account_status(status)
        mapped.append(
            {
                "id": account.get("id"),
                "label": account.get("label") or account.get("displayName") or "",
                "number": account.get("userName") or "",
                "server": account.get("sipServer") or "",
                "status": str(status),
                "status_text": text,
                "registered": text == "Registered",
            }
        )
    return mapped


def map_wifi(raw: dict[str, Any]) -> dict[str, Any]:
    """Translate the Wi-Fi info endpoint, including a clamped percentage."""
    connected = str(raw.get("constatus")) == "1"
    signal = as_int(raw.get("signal"))
    return {
        "connected": connected,
        "ssid": (raw.get("ssid") or "") if connected else "",
        "signal": signal,
        "signal_percent": min(100, round(signal / 4 * 100)) if connected else None,
        "channel": raw.get("channel"),
        "speed": raw.get("speed"),
        "freq": raw.get("fre"),
        "mac": raw.get("mac") or "",
    }


def phone_info(device: dict[str, Any], host: str) -> dict[str, Any]:
    """Build the device dictionary shown by the entities."""
    return {
        "name": device.get("phoneName") or "Yealink",
        "firmware": device.get("firmware") or "",
        "hardware": device.get("hardware") or "",
        "mac": device.get("mac") or "",
        "ip": host,
    }


def account_by_id(
    accounts: list[dict[str, Any]], account_id: Any
) -> dict[str, Any] | None:
    """Return the account with this ID, comparing IDs as strings."""
    wanted = str(account_id)
    for account in accounts:
        if str(account.get("id")) == wanted:
            return account
    return None


def new_accounts(
    accounts: list[dict[str, Any]], seen: set[str]
) -> list[dict[str, Any]]:
    """Return the accounts that do not have entities yet.

    ``seen`` is updated in place with the returned account IDs.
    """
    fresh: list[dict[str, Any]] = []
    for account in accounts:
        account_id = str(account.get("id"))
        if account_id in seen:
            continue
        seen.add(account_id)
        fresh.append(account)
    return fresh
