"""Yealink T5x phone integration for Home Assistant."""

from __future__ import annotations

import logging
import socket
from typing import Any

import voluptuous as vol
from aiohttp import web
from homeassistant.components import webhook
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    ConfigEntryNotReady,
    HomeAssistantError,
)
from homeassistant.helpers import config_validation as cv

from .api import Yealink, YealinkError, is_wrong_password
from .const import (
    ACTION_URL_EVENTS,
    ATTR_ENTRY_ID,
    CONF_CONFIGURE_SYSLOG,
    CONF_ENABLE_CALL_CONTROL,
    CONF_ENABLE_HEADSET,
    CONF_ENABLE_RINGING,
    CONF_HOST,
    CONF_PASSWORD,
    CONF_TLS_FINGERPRINT,
    CONF_USERNAME,
    CONF_VERIFY_TLS,
    CONF_WEBHOOK_ID,
    DOMAIN,
    FORWARD_MODES,
    call_control_enabled,
    is_mac,
    known_macs,
    migrated_entry_data,
    new_webhook_id,
    normalize_mac,
    syslog_port,
)
from .coordinator import YealinkCoordinator
from .model import find_call_for_redial, is_active_account, push_source_trusted
from .netutil import local_ip_for_host
from .runtime import YealinkRuntime
from .syslog import SyslogReceiver, async_start_syslog

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

PLATFORMS: list[Platform] = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.SWITCH,
    Platform.TEXT,
    Platform.NUMBER,
    Platform.EVENT,
]

SERVICE_DIAL = "dial"
SERVICE_HANGUP = "hangup"
SERVICE_REBOOT = "reboot"
SERVICE_REDIAL = "redial"
SERVICE_SET_DND = "set_dnd"
SERVICE_SET_CALL_FORWARD = "set_call_forward"

REDIAL_DIRECTIONS = ("any", "dialed", "received", "missed")

SERVICE_DIAL_SCHEMA = vol.Schema(
    {
        vol.Required("number"): cv.string,
        vol.Optional("account", default="Auto"): cv.string,
        vol.Optional(ATTR_ENTRY_ID): cv.string,
    }
)

SERVICE_TARGET_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_ENTRY_ID): cv.string,
    }
)

SERVICE_REDIAL_SCHEMA = vol.Schema(
    {
        vol.Optional("direction", default="any"): vol.In(REDIAL_DIRECTIONS),
        vol.Optional("account", default="Auto"): cv.string,
        vol.Optional(ATTR_ENTRY_ID): cv.string,
    }
)

SERVICE_SET_DND_SCHEMA = vol.Schema(
    {
        vol.Required("enabled"): cv.boolean,
        vol.Optional("account"): cv.string,
        vol.Optional(ATTR_ENTRY_ID): cv.string,
    }
)

SERVICE_SET_CALL_FORWARD_SCHEMA = vol.Schema(
    {
        vol.Required("mode"): vol.In(FORWARD_MODES),
        vol.Optional("enabled"): cv.boolean,
        vol.Optional("target"): cv.string,
        vol.Optional("delay"): vol.All(
            vol.Coerce(int), vol.Range(min=0, max=120)
        ),
        vol.Optional("account"): cv.string,
        vol.Optional(ATTR_ENTRY_ID): cv.string,
    }
)


async def async_setup(hass: HomeAssistant, config: dict[str, Any]) -> bool:
    """Register the integration-wide services."""
    _register_services(hass)
    return True


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Migrate an old config entry to the current schema."""
    if entry.version > 2:
        _LOGGER.error(
            "Cannot migrate %s from unknown version %s", entry.title, entry.version
        )
        return False
    if entry.version < 2:
        hass.config_entries.async_update_entry(
            entry,
            data=migrated_entry_data(entry.data),
            version=2,
        )
        _LOGGER.info("Migrated %s to config entry version 2", entry.title)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up one phone from a config entry."""
    host = entry.data[CONF_HOST]
    try:
        client = Yealink(
            host,
            entry.data[CONF_USERNAME],
            entry.data[CONF_PASSWORD],
            verify_tls=bool(entry.data.get(CONF_VERIFY_TLS, False)),
            cert_fingerprint=entry.data.get(CONF_TLS_FINGERPRINT) or None,
            timeout=15.0,
        )
    except YealinkError as exc:
        raise ConfigEntryNotReady(f"Invalid TLS configuration: {exc}") from exc

    try:
        await hass.async_add_executor_job(client.login)
        info = await hass.async_add_executor_job(client.info, ["wui.device"])
    except YealinkError as exc:
        if is_wrong_password(exc):
            raise ConfigEntryAuthFailed(
                "The phone rejected the configured credentials"
            ) from exc
        raise ConfigEntryNotReady(f"Could not connect to {host}: {exc}") from exc

    mac = normalize_mac(info.get("wui.device.mac") or "")
    if is_mac(mac) and not entry.unique_id:
        hass.config_entries.async_update_entry(entry, unique_id=mac)

    options = entry.options
    ringing_enabled = bool(options.get(CONF_ENABLE_RINGING, True))
    webhook_id: str | None = entry.data.get(CONF_WEBHOOK_ID)
    if ringing_enabled and not webhook_id:
        webhook_id = new_webhook_id()
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_WEBHOOK_ID: webhook_id}
        )

    # Register this only after unique ID and webhook ID are settled; updating
    # the entry triggers the listener, which would otherwise reload an entry
    # that is still being set up.
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    syslog: SyslogReceiver | None = None
    previous_syslog: dict[str, str] | None = None

    if options.get(CONF_ENABLE_HEADSET, True):
        port = syslog_port(options)
        syslog, _transport = await async_start_syslog(hass, port, host)
        if syslog is not None and options.get(CONF_CONFIGURE_SYSLOG, True):
            previous_syslog = await hass.async_add_executor_job(
                _configure_phone_syslog, client, host, port
            )

    action_uri_ip: str | None = None
    action_uri_added = False
    if options.get(CONF_ENABLE_CALL_CONTROL, True):
        action_uri_ip = await hass.async_add_executor_job(local_ip_for_host, host)
        try:
            action_uri_added = await hass.async_add_executor_job(
                _ensure_action_uri, client, action_uri_ip
            )
            if action_uri_added:
                _LOGGER.info(
                    "Added Home Assistant to the phone's Action URI allow list"
                )
        except YealinkError as exc:
            _LOGGER.warning("Could not update the Action URI allow list: %s", exc)

    previous_action_urls: dict[str, str] | None = None
    if ringing_enabled and webhook_id:
        http_port = getattr(getattr(hass, "http", None), "server_port", 8123)
        base_url = await hass.async_add_executor_job(
            _webhook_base_url, host, int(http_port or 8123)
        )
        if base_url is None:
            _LOGGER.warning(
                "Could not determine the local address for ringing events; "
                "the phone's Action URLs were not configured"
            )
        else:
            previous_action_urls = await hass.async_add_executor_job(
                _configure_phone_action_urls, client, base_url, webhook_id
            )

    coordinator = YealinkCoordinator(hass, entry, client, syslog)
    try:
        await coordinator.async_config_entry_first_refresh()
    except (ConfigEntryAuthFailed, ConfigEntryNotReady):
        if syslog is not None:
            syslog.close()
        if action_uri_added and action_uri_ip:
            try:
                await hass.async_add_executor_job(
                    client.remove_action_uri_ip, action_uri_ip
                )
            except YealinkError as exc:
                _LOGGER.warning(
                    "Could not remove Home Assistant from the Action URI "
                    "allow list: %s",
                    exc,
                )
        if previous_action_urls:
            try:
                await hass.async_add_executor_job(
                    _restore_phone_action_urls, client, previous_action_urls
                )
            except YealinkError as exc:
                _LOGGER.warning(
                    "Could not restore the phone Action URL settings: %s", exc
                )
        if previous_syslog:
            try:
                await hass.async_add_executor_job(
                    _restore_phone_syslog, client, previous_syslog
                )
            except YealinkError as exc:
                _LOGGER.warning("Could not restore the phone syslog settings: %s", exc)
        raise

    entry.runtime_data = YealinkRuntime(
        entry=entry,
        client=client,
        coordinator=coordinator,
        syslog=syslog,
        previous_syslog=previous_syslog,
        previous_action_urls=previous_action_urls,
        local_ip=action_uri_ip,
        action_uri_added=action_uri_added,
    )

    if ringing_enabled and webhook_id:
        phone_ip = await hass.async_add_executor_job(_resolve_phone_ip, host)
        trusted_macs = known_macs(entry.unique_id, entry.data)
        webhook.async_register(
            hass,
            DOMAIN,
            f"Yealink {entry.title}",
            webhook_id,
            _make_ringing_handler(entry, coordinator, phone_ip, trusted_macs),
            allowed_methods=("GET", "POST"),
            local_only=False,
        )
        entry.async_on_unload(lambda: webhook.async_unregister(hass, webhook_id))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload one phone."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if not unload_ok:
        return False
    runtime: YealinkRuntime | None = getattr(entry, "runtime_data", None)
    if runtime is not None:
        if runtime.syslog is not None:
            runtime.syslog.close()
        if runtime.action_uri_added and runtime.local_ip:
            try:
                await hass.async_add_executor_job(
                    runtime.client.remove_action_uri_ip, runtime.local_ip
                )
            except YealinkError as exc:
                _LOGGER.warning(
                    "Could not remove Home Assistant from the Action URI "
                    "allow list: %s",
                    exc,
                )
        if runtime.previous_action_urls:
            try:
                await hass.async_add_executor_job(
                    _restore_phone_action_urls,
                    runtime.client,
                    runtime.previous_action_urls,
                )
            except YealinkError as exc:
                _LOGGER.warning(
                    "Could not restore the phone Action URL settings: %s", exc
                )
        if runtime.previous_syslog:
            try:
                await hass.async_add_executor_job(
                    _restore_phone_syslog,
                    runtime.client,
                    runtime.previous_syslog,
                )
            except YealinkError as exc:
                _LOGGER.warning("Could not restore the phone syslog settings: %s", exc)
    entry.runtime_data = None
    return unload_ok


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload the entry when its options change."""
    await hass.config_entries.async_reload(entry.entry_id)


# --------------------------------------------------------------------------- services


def _register_services(hass: HomeAssistant) -> None:
    if hass.services.has_service(DOMAIN, SERVICE_DIAL):
        return

    async def handle_dial(call: ServiceCall) -> None:
        runtime = _runtime_for_call(hass, call)
        _require_call_control(runtime)
        number = str(call.data["number"]).strip()
        if not number:
            raise HomeAssistantError("The dial number must not be empty")
        account = str(call.data.get("account") or "Auto")
        try:
            await hass.async_add_executor_job(runtime.client.dial, number, account)
        except YealinkError as exc:
            raise HomeAssistantError(f"Dial failed: {exc}") from exc
        await runtime.coordinator.async_request_refresh()

    async def handle_redial(call: ServiceCall) -> None:
        runtime = _runtime_for_call(hass, call)
        _require_call_control(runtime)
        coordinator_data = runtime.coordinator.data
        calls = coordinator_data.call_log if coordinator_data is not None else []
        direction = str(call.data.get("direction") or "any")
        selected = find_call_for_redial(calls, direction)
        if selected is None:
            raise HomeAssistantError("No matching call in the phone's call log")
        number = str(selected.get("number") or "").strip()
        if not number:
            raise HomeAssistantError("The selected call has no number")
        account = str(call.data.get("account") or "Auto")
        try:
            await hass.async_add_executor_job(runtime.client.dial, number, account)
        except YealinkError as exc:
            raise HomeAssistantError(f"Redial failed: {exc}") from exc
        await runtime.coordinator.async_request_refresh()

    async def handle_hangup(call: ServiceCall) -> None:
        runtime = _runtime_for_call(hass, call)
        _require_call_control(runtime)
        try:
            await hass.async_add_executor_job(runtime.client.hangup)
        except YealinkError as exc:
            raise HomeAssistantError(f"Hangup failed: {exc}") from exc
        await runtime.coordinator.async_request_refresh()

    async def handle_reboot(call: ServiceCall) -> None:
        runtime = _runtime_for_call(hass, call)
        try:
            await hass.async_add_executor_job(runtime.client.reboot)
        except YealinkError as exc:
            raise HomeAssistantError(f"Reboot failed: {exc}") from exc

    async def handle_set_dnd(call: ServiceCall) -> None:
        runtime = _runtime_for_call(hass, call)
        account_id = _resolve_account(runtime, call.data.get("account"))
        try:
            await runtime.coordinator.async_set_dnd(
                account_id, bool(call.data["enabled"])
            )
        except YealinkError as exc:
            raise HomeAssistantError(f"Could not set DND: {exc}") from exc

    async def handle_set_call_forward(call: ServiceCall) -> None:
        runtime = _runtime_for_call(hass, call)
        account_id = _resolve_account(runtime, call.data.get("account"))
        mode = str(call.data["mode"])
        enabled = call.data.get("enabled")
        target = call.data.get("target")
        delay = call.data.get("delay")
        if enabled is None and target is None and delay is None:
            raise HomeAssistantError(
                "Provide at least one of enabled, target or delay"
            )
        if delay is not None and mode != "no_answer":
            raise HomeAssistantError(
                "delay is only supported for mode no_answer"
            )
        try:
            await runtime.coordinator.async_set_call_forward(
                account_id,
                mode,
                enabled=enabled,
                target=target,
                delay=delay,
            )
        except YealinkError as exc:
            raise HomeAssistantError(f"Could not set call forward: {exc}") from exc

    hass.services.async_register(
        DOMAIN, SERVICE_DIAL, handle_dial, schema=SERVICE_DIAL_SCHEMA
    )
    hass.services.async_register(
        DOMAIN, SERVICE_REDIAL, handle_redial, schema=SERVICE_REDIAL_SCHEMA
    )
    hass.services.async_register(
        DOMAIN, SERVICE_HANGUP, handle_hangup, schema=SERVICE_TARGET_SCHEMA
    )
    hass.services.async_register(
        DOMAIN, SERVICE_REBOOT, handle_reboot, schema=SERVICE_TARGET_SCHEMA
    )
    hass.services.async_register(
        DOMAIN, SERVICE_SET_DND, handle_set_dnd, schema=SERVICE_SET_DND_SCHEMA
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_CALL_FORWARD,
        handle_set_call_forward,
        schema=SERVICE_SET_CALL_FORWARD_SCHEMA,
    )


def _resolve_account(runtime: YealinkRuntime, account: str | None) -> str:
    """Resolve a SIP account ID for the forward/DND services."""
    data = runtime.coordinator.data
    accounts = data.accounts if data is not None else []
    if account is not None:
        wanted = account.strip()
        if not wanted:
            raise HomeAssistantError("The SIP account must not be empty")
        for candidate in accounts:
            if str(candidate.get("id")) == wanted:
                if not is_active_account(candidate):
                    raise HomeAssistantError(
                        f"SIP account {wanted} is not active (not registered)"
                    )
                return wanted
        raise HomeAssistantError(f"Unknown SIP account: {wanted}")
    active = [candidate for candidate in accounts if is_active_account(candidate)]
    if not active:
        raise HomeAssistantError("No active SIP account is configured")
    if len(active) > 1:
        raise HomeAssistantError(
            "Multiple active SIP accounts are configured; pass account to select one"
        )
    return str(active[0].get("id"))


def _require_call_control(runtime: YealinkRuntime) -> None:
    """Raise when call control is disabled for this phone."""
    if not call_control_enabled(runtime.entry.options):
        raise HomeAssistantError(
            "Call control is disabled for this phone; enable it in the "
            "integration options"
        )


def _runtime_for_call(hass: HomeAssistant, call: ServiceCall) -> YealinkRuntime:
    runtimes: dict[str, YealinkRuntime] = {
        entry.entry_id: runtime
        for entry in hass.config_entries.async_entries(DOMAIN)
        if (runtime := getattr(entry, "runtime_data", None)) is not None
    }
    entry_id = call.data.get(ATTR_ENTRY_ID)
    if entry_id:
        runtime = runtimes.get(entry_id)
        if runtime is None:
            raise HomeAssistantError(f"Unknown config entry: {entry_id}")
        return runtime
    if len(runtimes) == 1:
        return next(iter(runtimes.values()))
    if not runtimes:
        raise HomeAssistantError("No Yealink phone is configured")
    raise HomeAssistantError(
        "Multiple phones are configured; pass entry_id to select one"
    )


# ------------------------------------------------------------------- phone helpers


def _ensure_action_uri(client: Yealink, ip: str | None) -> bool:
    if not ip:
        return False
    return client.ensure_action_uri_ip(ip)


def _configure_phone_syslog(
    client: Yealink, host: str, port: int
) -> dict[str, str] | None:
    """Point the phone's syslog at Home Assistant.

    Returns the previous values when something was changed, so they can be
    restored on unload.
    """
    ip = local_ip_for_host(host)
    if not ip:
        _LOGGER.warning("Could not determine the local IP for syslog")
        return None

    wanted = {
        "SyslogSwitch": "1",
        "SyslogServerName": ip,
        "SyslogServerPort": str(port),
        "SyslogTransportType": "0",
    }
    try:
        current = client.read_config(list(wanted), page="SettingConfig")
    except YealinkError as exc:
        _LOGGER.warning("Could not read the phone syslog settings: %s", exc)
        return None

    previous = {key: str(current.get(key) or "") for key in wanted}
    if all(previous[key] == value for key, value in wanted.items()):
        return None

    try:
        client.write_config(wanted, page="SettingConfig")
    except YealinkError as exc:
        _LOGGER.warning("Could not update the phone syslog settings: %s", exc)
        return None

    _LOGGER.info("Pointed the phone syslog at %s:%s", ip, port)
    return previous


def _restore_phone_syslog(client: Yealink, previous: dict[str, str]) -> None:
    client.write_config(previous, page="SettingConfig")


def _webhook_base_url(host: str, http_port: int) -> str | None:
    """Return the local HTTP URL the phone can call for Action URL events."""
    ip = local_ip_for_host(host)
    if not ip:
        return None
    return f"http://{ip}:{http_port}"


def _resolve_phone_ip(host: str) -> str | None:
    """Resolve the configured phone host to an IPv4 address for push checks."""
    hostname = host.split(":", 1)[0] if host.count(":") == 1 else host
    try:
        return socket.gethostbyname(hostname)
    except OSError:
        return None


def _action_url(base_url: str, webhook_id: str, event: str) -> str:
    """Build the Action URL for one event; Yealink fills the $variables."""
    return (
        f"{base_url}/api/webhook/{webhook_id}"
        f"?event={event}&remote=$remote&display_remote=$display_remote"
        f"&local=$local&call_id=$call_id"
    )


def _configure_phone_action_urls(
    client: Yealink, base_url: str, webhook_id: str
) -> dict[str, str] | None:
    """Point the phone's Action URLs at the Home Assistant webhook.

    Returns the previous values when something was changed so they can be
    restored on unload.
    """
    wanted = {
        key: _action_url(base_url, webhook_id, event)
        for key, event in ACTION_URL_EVENTS.items()
    }
    try:
        current = client.read_config(list(wanted), page="FeaturesActionUrl")
    except YealinkError as exc:
        _LOGGER.warning("Could not read the phone Action URL settings: %s", exc)
        return None

    previous = {key: str(current.get(key) or "") for key in wanted}
    if all(previous[key] == value for key, value in wanted.items()):
        return None

    try:
        client.write_config(wanted, page="FeaturesActionUrl")
    except YealinkError as exc:
        _LOGGER.warning("Could not update the phone Action URL settings: %s", exc)
        return None

    _LOGGER.info("Pointed the phone's Action URLs at Home Assistant")
    return previous


def _restore_phone_action_urls(client: Yealink, previous: dict[str, str]) -> None:
    client.write_config(previous, page="FeaturesActionUrl")


def _make_ringing_handler(
    entry: ConfigEntry,
    coordinator: YealinkCoordinator,
    phone_ip: str | None,
    trusted_macs: set[str],
):
    async def handle(
        hass: HomeAssistant, webhook_id: str, request: web.Request
    ) -> web.Response:
        if not push_source_trusted(
            request.remote,
            request.headers.get("User-Agent"),
            phone_ip,
            trusted_macs,
        ):
            _LOGGER.warning(
                "Rejected Yealink call event from %s for %s",
                request.remote,
                entry.title,
            )
            return web.Response(status=200, text="OK")
        event = str(request.query.get("event") or "")
        if event:
            coordinator.async_handle_call_event(
                event,
                {
                    "remote": str(request.query.get("remote") or ""),
                    "display_remote": str(
                        request.query.get("display_remote") or ""
                    ),
                    "local": str(request.query.get("local") or ""),
                    "call_id": str(request.query.get("call_id") or ""),
                },
            )
        return web.Response(status=200, text="OK")

    return handle
