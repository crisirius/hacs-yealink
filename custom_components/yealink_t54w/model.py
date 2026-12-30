"""Pure translation of raw phone responses into the coordinator snapshot.

The functions here use the standard library only, so they can be tested
without Home Assistant.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .const import (
    CALL_TYPES,
    DND_FIELD,
    DND_MODE_FIELD,
    FORWARD_FIELDS,
    FORWARD_MODE_FIELD,
    as_bool,
    as_int,
    is_mac,
    normalize_mac,
    trans_account_status,
)

#: Event types the phone sends via Action URL, in Action URL order.
CALL_EVENT_TYPES: tuple[str, ...] = (
    "incoming",
    "outgoing",
    "established",
    "terminated",
    "missed",
    "canceled",
    "busy_to_idle",
    "rejected",
)

#: How long a pushed "incoming" event keeps the phone in the ringing state
#: when the clearing event was lost (for example during a network glitch).
#: The phone allows ring durations up to 3600 s; 180 s covers the default
#: while still recovering from a lost clear event reasonably quickly.
RINGING_TIMEOUT = 180.0

_RINGING_CLEAR_EVENTS = frozenset(
    {
        "outgoing",
        "established",
        "terminated",
        "missed",
        "canceled",
        "busy_to_idle",
        "rejected",
    }
)
_UA_MAC_RE = re.compile(r"\b(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b")


@dataclass
class PhoneData:
    """Snapshot of the phone state."""

    talking: bool
    ringing: bool
    call_state: str
    phone: dict[str, Any]
    accounts: list[dict[str, Any]]
    wifi: dict[str, Any]
    headset: dict[str, Any] | None
    last_call: dict[str, Any] | None
    call_log: list[dict[str, Any]]
    polled_at: datetime
    poll_count: int
    last_call_event: dict[str, Any] | None = None
    forwards: dict[str, dict[str, Any]] = field(default_factory=dict)


def is_active_account(account: Mapping[str, Any]) -> bool:
    """Return whether the SIP account is configured and registered."""
    return bool(account.get("registered"))


def account_config_field(field_name: str, account_id: str) -> str:
    """Return the custom-mode config field name for one account."""
    return f"Account{field_name}.{account_id}"


def _config_field(field_name: str, account_id: str, custom: bool) -> str:
    return account_config_field(field_name, account_id) if custom else field_name


def forward_read_fields(
    accounts: Iterable[Mapping[str, Any]],
    *,
    custom_forward: bool,
    custom_dnd: bool,
) -> list[str]:
    """Return the custom-mode config fields needed for active accounts."""
    fields: list[str] = []

    def add(name: str) -> None:
        if name not in fields:
            fields.append(name)

    for account in accounts:
        if not is_active_account(account):
            continue
        account_id = str(account.get("id"))
        if custom_forward:
            for switch_field, target_field, delay_field in FORWARD_FIELDS.values():
                add(account_config_field(switch_field, account_id))
                add(account_config_field(target_field, account_id))
                if delay_field:
                    add(account_config_field(delay_field, account_id))
        if custom_dnd:
            add(account_config_field(DND_FIELD, account_id))
    return fields


def _forward_entry(
    mode: str, account_id: str, raw: Mapping[str, Any], custom: bool
) -> dict[str, Any]:
    switch_field, target_field, delay_field = FORWARD_FIELDS[mode]

    def get(name: str) -> Any:
        return raw.get(_config_field(name, account_id, custom), "")

    entry: dict[str, Any] = {
        "enabled": as_bool(get(switch_field)),
        "target": str(get(target_field) or ""),
    }
    if delay_field:
        entry["delay"] = as_int(get(delay_field), 0)
    return entry


def map_forward_settings(
    raw: Mapping[str, Any], accounts: list[dict[str, Any]]
) -> dict[str, dict[str, Any]]:
    """Map the raw FeaturesForward config to one dict per SIP account."""
    custom_forward = str(raw.get(FORWARD_MODE_FIELD) or "") == "1"
    custom_dnd = str(raw.get(DND_MODE_FIELD) or "") == "1"
    result: dict[str, dict[str, Any]] = {}
    for account in accounts:
        account_id = str(account.get("id"))
        dnd = as_bool(raw.get(_config_field(DND_FIELD, account_id, custom_dnd), ""))
        result[account_id] = {
            "account_id": account_id,
            "active": is_active_account(account),
            "forward_mode": "custom" if custom_forward else "phone",
            "dnd_mode": "custom" if custom_dnd else "phone",
            "dnd": dnd,
            "always": _forward_entry("always", account_id, raw, custom_forward),
            "busy": _forward_entry("busy", account_id, raw, custom_forward),
            "no_answer": _forward_entry(
                "no_answer", account_id, raw, custom_forward
            ),
        }
    return result


def dnd_write_fields(
    enabled: bool, account_id: str, *, custom: bool
) -> dict[str, str]:
    """Build the phone config fields for a DND write."""
    return {
        _config_field(DND_FIELD, account_id, custom): "1" if enabled else "0"
    }


def forward_write_fields(
    mode: str,
    account_id: str,
    *,
    custom: bool,
    enabled: bool | None = None,
    target: str | None = None,
    delay: int | None = None,
) -> dict[str, str]:
    """Build the phone config fields for a call-forward write."""
    if mode not in FORWARD_FIELDS:
        raise ValueError(f"unknown forward mode: {mode!r}")
    switch_field, target_field, delay_field = FORWARD_FIELDS[mode]
    values: dict[str, str] = {}
    if enabled is not None:
        values[_config_field(switch_field, account_id, custom)] = (
            "1" if enabled else "0"
        )
    if target is not None:
        values[_config_field(target_field, account_id, custom)] = str(target)
    if delay is not None:
        if delay_field is None:
            raise ValueError("delay is only supported for no_answer forward")
        values[_config_field(delay_field, account_id, custom)] = str(int(delay))
    return values


def normalize_call_event(
    payload: Mapping[str, Any], received_at: datetime
) -> dict[str, Any] | None:
    """Translate a raw Action URL query payload into a call-event dict.

    Returns ``None`` when the event type is missing, empty or unknown.
    """
    event = str(payload.get("event") or "").strip()
    if event not in CALL_EVENT_TYPES:
        return None
    number = str(payload.get("remote") or "").strip()
    name = str(payload.get("display_remote") or "").strip()
    return {
        "type": event,
        "number": number,
        "name": name or number,
        "local": str(payload.get("local") or "").strip(),
        "call_id": str(payload.get("call_id") or "").strip(),
        "received_at": received_at.isoformat(),
    }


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


def ringing_after_event(
    ringing_since: float | None, event: str, now: float
) -> float | None:
    """Return the new timestamp for a pushed call event."""
    if event == "incoming":
        return now
    if event in _RINGING_CLEAR_EVENTS:
        return None
    return ringing_since


def ringing_is_active(
    ringing_since: float | None, now: float, timeout: float = RINGING_TIMEOUT
) -> bool:
    """Whether an incoming call is still ringing at ``now``."""
    if ringing_since is None:
        return False
    return 0 <= now - ringing_since < timeout


def call_state(talking: bool, ringing: bool) -> str:
    """Combine the polled talking flag with the pushed ringing flag."""
    if talking:
        return "in_call"
    if ringing:
        return "ringing"
    return "idle"


def parse_phone_mac(user_agent: str | None) -> str | None:
    """Extract the MAC address Yealink phones put in their User-Agent."""
    if not user_agent:
        return None
    match = _UA_MAC_RE.search(user_agent)
    if match is None:
        return None
    normalized = normalize_mac(match.group(0))
    return normalized if is_mac(normalized) else None


def push_source_trusted(
    source_ip: str | None,
    user_agent: str | None,
    phone_ip: str | None,
    known_macs: Iterable[str],
) -> bool:
    """Accept a push from the configured phone IP or from a known phone MAC."""
    mac = parse_phone_mac(user_agent)
    if mac is not None and mac in set(known_macs):
        return True
    return bool(phone_ip and source_ip and source_ip == phone_ip)


def find_call_for_redial(
    calls: list[dict[str, Any]], direction: str = "any"
) -> dict[str, Any] | None:
    """Return the newest call with a number matching ``direction``."""
    wanted = str(direction or "any").strip().casefold()
    for call in calls:
        number = str(call.get("number") or "").strip()
        if not number:
            continue
        if wanted == "any":
            return call
        if str(call.get("direction") or "").strip().casefold() == wanted:
            return call
    return None
