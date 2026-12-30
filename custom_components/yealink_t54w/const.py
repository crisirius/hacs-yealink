"""Constants for the Yealink T5x integration."""

from __future__ import annotations

import secrets
from collections.abc import Iterable, Mapping
from typing import Any, Final

DOMAIN: Final = "yealink_t54w"

MANUFACTURER: Final = "Yealink"

CONF_HOST: Final = "host"
CONF_USERNAME: Final = "username"
CONF_PASSWORD: Final = "password"
CONF_VERIFY_TLS: Final = "verify_tls"
CONF_TLS_FINGERPRINT: Final = "tls_fingerprint"
CONF_SCAN_INTERVAL: Final = "scan_interval"
CONF_ENABLE_CALL_CONTROL: Final = "enable_call_control"
CONF_ENABLE_HEADSET: Final = "enable_headset"
CONF_SYSLOG_PORT: Final = "syslog_port"
CONF_CONFIGURE_SYSLOG: Final = "configure_syslog"
CONF_ENABLE_RINGING: Final = "enable_ringing"
CONF_WEBHOOK_ID: Final = "webhook_id"

# Yealink T5x Action URL settings (Features > Action URL) mapped to the event
# names our webhook receives.  The incoming event drives the ringing state;
# the clearing events end it even when the call is never answered.
ACTION_URL_EVENTS: Final[dict[str, str]] = {
    "AUIncomingCall": "incoming",
    "AUCallOut": "outgoing",
    "AUEstablished": "established",
    "AUTerminated": "terminated",
    "AUMissedCall": "missed",
    "AUCallRemoteCanceled": "canceled",
    "AUBusyToIdle": "busy_to_idle",
    "AURejectIncomingCall": "rejected",
}

# MACs a phone is known by.  One phone reports a different MAC per interface,
# so DHCP discovery can announce one the entry was never created with.
CONF_KNOWN_MACS: Final = "known_macs"

# Yealink T5x web UI page and field names for Features > Forward & DND.
# Phone mode uses the top-level fields; custom mode prefixes the field with
# ``Account<Field>.<account_id>``.
FORWARD_CONFIG_PAGE: Final = "FeaturesForward"
FORWARD_MODES: Final = ("always", "busy", "no_answer")
FORWARD_FIELDS: Final[dict[str, tuple[str, str, str | None]]] = {
    "always": ("AlwaysForwardSwitch", "AlwaysForwardTarget", None),
    "busy": ("BusyForwardSwitch", "BusyForwardTarget", None),
    "no_answer": (
        "NoAnswerForwardSwitch",
        "NoAnswerForwardTarget",
        "NoAnswerForwardDelayTime",
    ),
}
DND_FIELD: Final = "DndStatus"
FORWARD_MODE_FIELD: Final = "ForwardMode"
DND_MODE_FIELD: Final = "DndMode"

DEFAULT_SCAN_INTERVAL: Final = 30
DEFAULT_SYSLOG_PORT: Final = 5514
DEFAULT_VERIFY_TLS: Final = False

MIN_SCAN_INTERVAL: Final = 10
MAX_SCAN_INTERVAL: Final = 600
MIN_SYSLOG_PORT: Final = 1024
MAX_SYSLOG_PORT: Final = 65535

ACCOUNT_REFRESH: Final = 60
CALLLOG_REFRESH: Final = 60
HEADSET_REFRESH: Final = 60
CALLLOG_LIMIT: Final = 20

ACCOUNT_STATUS: Final[dict[str, str]] = {
    "0": "Disabled",
    "1": "Registering",
    "2": "Registered",
    "3": "Register Failed",
    "6": "Inexistence",
}

CALL_TYPES: Final[dict[str, str]] = {
    "0": "All",
    "1": "Dialed",
    "2": "Received",
    "3": "Missed",
    "4": "Forwarded",
}

ATTR_ENTRY_ID: Final = "entry_id"

_MAC_SEPARATORS = str.maketrans("", "", ":-. \t\r\n")
_HEX_DIGITS = frozenset("0123456789abcdef")


def call_control_enabled(options: Mapping[str, Any]) -> bool:
    """Return whether dial and hangup features are enabled for an entry."""
    return bool(options.get(CONF_ENABLE_CALL_CONTROL, True))


def as_int(value: Any, default: int = 0) -> int:
    """Convert ``value`` to int, falling back when the phone sends junk."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _clamped(value: Any, minimum: int, maximum: int, default: int) -> int:
    """Return ``value`` as int, clamped into ``[minimum, maximum]``."""
    number = as_int(value, default=default)
    return max(minimum, min(maximum, number))


def scan_interval(options: Mapping[str, Any]) -> int:
    """Return the poll interval from the options, always inside the form range."""
    return _clamped(
        options.get(CONF_SCAN_INTERVAL),
        MIN_SCAN_INTERVAL,
        MAX_SCAN_INTERVAL,
        DEFAULT_SCAN_INTERVAL,
    )


def syslog_port(options: Mapping[str, Any]) -> int:
    """Return the syslog port from the options, always inside the valid range."""
    return _clamped(
        options.get(CONF_SYSLOG_PORT),
        MIN_SYSLOG_PORT,
        MAX_SYSLOG_PORT,
        DEFAULT_SYSLOG_PORT,
    )


def normalize_mac(value: str) -> str:
    """Return a MAC address as lowercase hex without separators."""
    return value.translate(_MAC_SEPARATORS).lower()


def is_mac(value: str) -> bool:
    """Return True when ``value`` looks like a 48-bit MAC address."""
    normalized = normalize_mac(value)
    return len(normalized) == 12 and all(char in _HEX_DIGITS for char in normalized)


def format_mac(value: str) -> str:
    """Return a colon-separated MAC address, or an empty string."""
    normalized = normalize_mac(value)
    if not is_mac(normalized):
        return ""
    return ":".join(normalized[index : index + 2] for index in range(0, 12, 2))


def resolve_unique_id(
    info_mac: str, dhcp_mac: str | None, host: str
) -> str:
    """Pick the most stable unique ID available for a config entry."""
    normalized = normalize_mac(info_mac)
    if is_mac(normalized):
        return normalized
    if dhcp_mac:
        normalized_dhcp = normalize_mac(dhcp_mac)
        if is_mac(normalized_dhcp):
            return normalized_dhcp
    return host.lower()


def known_macs(unique_id: str | None, data: Mapping[str, Any]) -> set[str]:
    """Return every normalised MAC that identifies one entry."""
    values: list[Any] = []
    if unique_id:
        values.append(unique_id)
    stored = data.get(CONF_KNOWN_MACS)
    if isinstance(stored, str):
        values.append(stored)
    elif isinstance(stored, Iterable):
        values.extend(stored)
    macs: set[str] = set()
    for value in values:
        if not isinstance(value, str):
            continue
        normalized = normalize_mac(value)
        if is_mac(normalized):
            macs.add(normalized)
    return macs


def discovery_target(
    mac: str,
    host: str,
    candidates: Iterable[tuple[str | None, Mapping[str, Any]]],
) -> int | None:
    """Return the index of the entry that already represents this phone.

    ``candidates`` holds ``(unique_id, entry_data)`` pairs for the existing
    entries.  An entry matches when it already knows ``mac``; a phone reports a
    different MAC per interface, so DHCP can announce one the entry has never
    seen.  In that case the first entry configured for the same ``host`` wins,
    which is then remembered through :func:`with_known_mac`.

    Trade-off: if a different phone later reuses the same IP before it was ever
    matched by MAC, this host fallback may associate that discovery once.  The
    next successful setup/poll records the real MACs and corrects the match.
    """
    normalized = normalize_mac(mac)
    wanted_host = host.strip().lower()
    host_match: int | None = None
    for index, (unique_id, data) in enumerate(candidates):
        if is_mac(normalized) and normalized in known_macs(unique_id, data):
            return index
        if host_match is None:
            configured = data.get(CONF_HOST)
            if (
                isinstance(configured, str)
                and configured.strip().lower() == wanted_host
            ):
                host_match = index
    return host_match


def with_known_mac(data: Mapping[str, Any], host: str, mac: str) -> dict[str, Any]:
    """Return entry data that follows ``host`` and remembers ``mac``."""
    updated = dict(data)
    updated[CONF_HOST] = host
    normalized = normalize_mac(mac)
    if not is_mac(normalized):
        return updated
    macs = known_macs(None, updated)
    macs.add(normalized)
    updated[CONF_KNOWN_MACS] = sorted(macs)
    return updated


def trans_account_status(code: Any) -> str:
    """Mirror the web UI's ``transAccountStatus()``."""
    code = str(code)
    if code in {"-1", "4", "7", "8", "9", "10"}:
        code = "1"
    elif code in {"5", "11"}:
        code = "2"
    return ACCOUNT_STATUS.get(code, "Unknown")


def as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).lower() in {"1", "true", "on", "yes"}


def pick(data: Mapping[str, Any], prefix: str) -> dict[str, Any]:
    """Return the keys under ``prefix`` with the prefix stripped."""
    return {
        key[len(prefix) :]: value
        for key, value in data.items()
        if key.startswith(prefix)
    }


def new_webhook_id() -> str:
    """Return a fresh unguessable webhook ID for the ringing push."""
    return secrets.token_hex(32)


def migrated_entry_data(data: Mapping[str, Any]) -> dict[str, Any]:
    """Return entry data migrated from schema version 1 to version 2."""
    migrated = dict(data)
    if CONF_KNOWN_MACS in migrated:
        stored = migrated.get(CONF_KNOWN_MACS)
        if isinstance(stored, str) or isinstance(stored, Iterable):
            macs = known_macs(None, migrated)
            if macs:
                migrated[CONF_KNOWN_MACS] = sorted(macs)
            else:
                migrated.pop(CONF_KNOWN_MACS, None)
        else:
            migrated.pop(CONF_KNOWN_MACS, None)
    if not migrated.get(CONF_WEBHOOK_ID):
        migrated[CONF_WEBHOOK_ID] = new_webhook_id()
    return migrated
