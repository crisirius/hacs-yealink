"""Config and options flow for the Yealink T5x integration."""

from __future__ import annotations

import ipaddress
import logging
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo

from .api import (
    Yealink,
    YealinkError,
    is_wrong_password,
    normalize_fingerprint,
)
from .const import (
    CONF_CONFIGURE_SYSLOG,
    CONF_ENABLE_CALL_CONTROL,
    CONF_ENABLE_HEADSET,
    CONF_ENABLE_RINGING,
    CONF_HOST,
    CONF_PASSWORD,
    CONF_SCAN_INTERVAL,
    CONF_SYSLOG_PORT,
    CONF_TLS_FINGERPRINT,
    CONF_USERNAME,
    CONF_VERIFY_TLS,
    CONF_WEBHOOK_ID,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_SYSLOG_PORT,
    DEFAULT_VERIFY_TLS,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MAX_SYSLOG_PORT,
    MIN_SCAN_INTERVAL,
    MIN_SYSLOG_PORT,
    discovery_target,
    new_webhook_id,
    normalize_mac,
    resolve_unique_id,
    with_known_mac,
)
from .discovery import DiscoveredPhone, scan_networks
from .netutil import (
    MAX_SCAN_NETWORKS,
    fallback_networks,
    is_virtual_adapter,
    networks_from_address,
    normalize_host,
)

_LOGGER = logging.getLogger(__name__)

PASSWORD_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


def _scan_interval_selector() -> NumberSelector:
    return NumberSelector(
        NumberSelectorConfig(
            min=MIN_SCAN_INTERVAL,
            max=MAX_SCAN_INTERVAL,
            step=1,
            mode=NumberSelectorMode.BOX,
            unit_of_measurement="s",
        )
    )


def _port_selector() -> NumberSelector:
    return NumberSelector(
        NumberSelectorConfig(
            min=MIN_SYSLOG_PORT,
            max=MAX_SYSLOG_PORT,
            step=1,
            mode=NumberSelectorMode.BOX,
        )
    )


def _phone_selector(phones: list[DiscoveredPhone]) -> SelectSelector:
    return SelectSelector(
        SelectSelectorConfig(
            options=[
                str(phone.host) for phone in sorted(phones, key=lambda p: p.host)
            ],
            mode=SelectSelectorMode.LIST,
        )
    )


def _option_fields(defaults: dict[str, Any]) -> dict[Any, Any]:
    """Polling and feature toggles shared by setup and the options flow."""
    return {
        vol.Optional(
            CONF_SCAN_INTERVAL,
            default=defaults.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
        ): _scan_interval_selector(),
        vol.Optional(
            CONF_ENABLE_CALL_CONTROL,
            default=defaults.get(CONF_ENABLE_CALL_CONTROL, True),
        ): cv.boolean,
        vol.Optional(
            CONF_ENABLE_HEADSET,
            default=defaults.get(CONF_ENABLE_HEADSET, True),
        ): cv.boolean,
        vol.Optional(
            CONF_SYSLOG_PORT,
            default=defaults.get(CONF_SYSLOG_PORT, DEFAULT_SYSLOG_PORT),
        ): _port_selector(),
        vol.Optional(
            CONF_CONFIGURE_SYSLOG,
            default=defaults.get(CONF_CONFIGURE_SYSLOG, True),
        ): cv.boolean,
        vol.Optional(
            CONF_ENABLE_RINGING,
            default=defaults.get(CONF_ENABLE_RINGING, True),
        ): cv.boolean,
    }


def _settings_schema(
    *, include_host: bool = False, defaults: dict[str, Any] | None = None
) -> vol.Schema:
    """Build the form with the connection and polling settings."""
    defaults = defaults or {}
    fields: dict[Any, Any] = {}

    if include_host:
        fields[
            vol.Required(CONF_HOST, default=defaults.get(CONF_HOST, ""))
        ] = cv.string
    fields[
        vol.Required(CONF_USERNAME, default=defaults.get(CONF_USERNAME, "admin"))
    ] = cv.string
    fields[vol.Required(CONF_PASSWORD)] = PASSWORD_SELECTOR
    fields[
        vol.Optional(
            CONF_VERIFY_TLS,
            default=defaults.get(CONF_VERIFY_TLS, DEFAULT_VERIFY_TLS),
        )
    ] = cv.boolean
    fields[
        vol.Optional(
            CONF_TLS_FINGERPRINT,
            default=defaults.get(CONF_TLS_FINGERPRINT, ""),
        )
    ] = TextSelector()
    fields.update(_option_fields(defaults))

    return vol.Schema(fields)


def _reconfigure_schema(defaults: dict[str, Any]) -> vol.Schema:
    """Settings that can be changed without removing the entry."""
    return vol.Schema(
        {
            vol.Required(
                CONF_HOST, default=defaults.get(CONF_HOST, "")
            ): cv.string,
            vol.Required(
                CONF_USERNAME, default=defaults.get(CONF_USERNAME, "admin")
            ): cv.string,
            vol.Optional(CONF_PASSWORD): PASSWORD_SELECTOR,
            vol.Optional(
                CONF_VERIFY_TLS,
                default=defaults.get(CONF_VERIFY_TLS, DEFAULT_VERIFY_TLS),
            ): cv.boolean,
            vol.Optional(
                CONF_TLS_FINGERPRINT,
                default=defaults.get(CONF_TLS_FINGERPRINT, ""),
            ): TextSelector(),
        }
    )


def _parse_fingerprint(value: Any) -> tuple[str | None, bool]:
    """Return (normalised fingerprint, valid).  Empty input is valid."""
    raw = str(value or "").strip()
    if not raw:
        return None, True
    normalized = normalize_fingerprint(raw)
    return normalized, normalized is not None


async def _async_local_networks(
    hass: HomeAssistant,
) -> list[ipaddress.IPv4Network]:
    """Return up to four private /24 networks to probe."""
    adapters: list[Any] = []
    try:
        from homeassistant.components.network import async_get_adapters

        adapters = await async_get_adapters(hass)
    except Exception:  # noqa: BLE001 - the network integration is optional
        _LOGGER.debug("Could not read the network adapters", exc_info=True)

    networks: list[ipaddress.IPv4Network] = []
    for adapter in adapters:
        if not adapter.get("enabled", True):
            continue
        if is_virtual_adapter(str(adapter.get("name") or "")):
            continue
        for ipv4 in adapter.get("ipv4") or []:
            networks.extend(
                networks_from_address(
                    str(ipv4.get("address") or ""),
                    ipv4.get("network_prefix"),
                )
            )

    if not networks:
        networks = await hass.async_add_executor_job(fallback_networks)

    unique: list[ipaddress.IPv4Network] = []
    for network in networks:
        if network not in unique:
            unique.append(network)
    return unique[:MAX_SCAN_NETWORKS]


class YealinkConfigFlow(ConfigFlow, domain=DOMAIN):  # type: ignore[call-arg]
    """Handle the UI setup."""

    VERSION = 2

    def __init__(self) -> None:
        super().__init__()
        self._discovered: list[DiscoveredPhone] = []
        self._host: str | None = None
        self._model: str | None = None
        self._dhcp_mac: str | None = None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="user",
            menu_options=["manual", "scan"],
        )

    async def async_step_manual(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return await self._async_validate_and_create(
                host=normalize_host(str(user_input[CONF_HOST])),
                user_input=user_input,
                step_id="manual",
                include_host=True,
            )

        return self.async_show_form(
            step_id="manual",
            data_schema=_settings_schema(include_host=True),
        )

    async def async_step_scan(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            host = str(user_input[CONF_HOST])
            phone = next(
                (item for item in self._discovered if item.host == host), None
            )
            self._host = host
            self._model = phone.model if phone else None
            return await self.async_step_credentials()

        networks = await _async_local_networks(self.hass)
        if not networks:
            _LOGGER.debug("No suitable local network available for the scan")
            return await self.async_step_scan_fallback()

        _LOGGER.debug(
            "Scanning %s for Yealink phones", ", ".join(str(net) for net in networks)
        )

        try:
            phones = await self.hass.async_add_executor_job(scan_networks, networks)
        except Exception:  # noqa: BLE001 - fall back to the manual entry
            _LOGGER.exception("The Yealink network scan failed")
            return await self.async_step_scan_fallback()

        if not phones:
            _LOGGER.debug(
                "No Yealink phone answered on %s",
                ", ".join(str(net) for net in networks),
            )
            return await self.async_step_scan_fallback()

        self._discovered = phones
        return self.async_show_form(
            step_id="scan",
            data_schema=vol.Schema(
                {vol.Required(CONF_HOST): _phone_selector(phones)}
            ),
            description_placeholders={"count": str(len(phones))},
        )

    async def async_step_scan_fallback(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the address when the scan did not find the phone."""
        if user_input is not None:
            self._host = normalize_host(str(user_input[CONF_HOST]))
            self._model = None
            return await self.async_step_credentials()

        return self.async_show_form(
            step_id="scan_fallback",
            data_schema=vol.Schema({vol.Required(CONF_HOST): TextSelector()}),
        )

    async def async_step_dhcp(
        self, discovery_info: DhcpServiceInfo
    ) -> ConfigFlowResult:
        """Handle a phone announced by the DHCP integration."""
        host = discovery_info.ip
        mac = normalize_mac(discovery_info.macaddress)
        await self.async_set_unique_id(mac)
        self._abort_if_unique_id_configured(updates={CONF_HOST: host})

        # A phone reports a different MAC per interface, so the announcement can
        # carry a MAC the entry was never created with.  Recognise that phone by
        # its other MACs or by its host instead of offering it as a new device.
        entries = self._async_current_entries()
        target = discovery_target(
            mac, host, [(entry.unique_id, entry.data) for entry in entries]
        )
        if target is not None:
            entry = entries[target]
            self.hass.config_entries.async_update_entry(
                entry, data=with_known_mac(entry.data, host, mac)
            )
            return self.async_abort(reason="already_configured")

        self.context["title_placeholders"] = {"name": host}
        self._host = host
        self._model = None
        self._dhcp_mac = mac
        return await self.async_step_credentials()

    async def async_step_credentials(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if self._host is None:
            return self.async_abort(reason="unknown")

        if user_input is not None:
            return await self._async_validate_and_create(
                host=self._host,
                user_input=user_input,
                step_id="credentials",
                include_host=False,
            )

        return self.async_show_form(
            step_id="credentials",
            data_schema=_settings_schema(),
            description_placeholders=self._placeholders(),
        )

    async def async_step_reauth(self, entry_data: dict[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        entry = self.hass.config_entries.async_get_entry(self.context["entry_id"])
        if entry is None:
            return self.async_abort(reason="reauth_failed")

        if user_input is not None:
            try:
                await self._async_validate(
                    entry.data[CONF_HOST],
                    entry.data[CONF_USERNAME],
                    user_input[CONF_PASSWORD],
                    entry.data.get(CONF_VERIFY_TLS, DEFAULT_VERIFY_TLS),
                    entry.data.get(CONF_TLS_FINGERPRINT) or None,
                )
            except YealinkError as exc:
                errors["base"] = (
                    "invalid_auth" if is_wrong_password(exc) else "cannot_connect"
                )
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Unexpected error while validating the phone")
                errors["base"] = "unknown"
            else:
                self.hass.config_entries.async_update_entry(
                    entry,
                    data={**entry.data, CONF_PASSWORD: user_input[CONF_PASSWORD]},
                )
                await self.hass.config_entries.async_reload(entry.entry_id)
                return self.async_abort(reason="reauth_successful")

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_PASSWORD): PASSWORD_SELECTOR}),
            errors=errors,
            description_placeholders={CONF_HOST: entry.data[CONF_HOST]},
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        entry = self.hass.config_entries.async_get_entry(self.context["entry_id"])
        if entry is None:
            return self.async_abort(reason="unknown")

        if user_input is not None:
            host = normalize_host(str(user_input[CONF_HOST]))
            username = str(user_input[CONF_USERNAME])
            password = str(user_input.get(CONF_PASSWORD) or entry.data[CONF_PASSWORD])
            verify_tls = bool(
                user_input.get(CONF_VERIFY_TLS, DEFAULT_VERIFY_TLS)
            )
            fingerprint, fingerprint_ok = _parse_fingerprint(
                user_input.get(CONF_TLS_FINGERPRINT)
            )
            if not fingerprint_ok:
                errors["base"] = "invalid_fingerprint"
            else:
                try:
                    await self._async_validate(
                        host, username, password, verify_tls, fingerprint
                    )
                except YealinkError as exc:
                    errors["base"] = (
                        "invalid_auth"
                        if is_wrong_password(exc)
                        else "cannot_connect"
                    )
                except Exception:  # noqa: BLE001
                    _LOGGER.exception("Unexpected error while validating the phone")
                    errors["base"] = "unknown"
                else:
                    data = {
                        **entry.data,
                        CONF_HOST: host,
                        CONF_USERNAME: username,
                        CONF_PASSWORD: password,
                        CONF_VERIFY_TLS: verify_tls,
                    }
                    if fingerprint:
                        data[CONF_TLS_FINGERPRINT] = fingerprint
                    else:
                        data.pop(CONF_TLS_FINGERPRINT, None)
                    self.hass.config_entries.async_update_entry(entry, data=data)
                    await self.hass.config_entries.async_reload(entry.entry_id)
                    return self.async_abort(reason="reconfigure_successful")

        defaults = dict(entry.data)
        if user_input is not None:
            defaults.update(user_input)
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=_reconfigure_schema(defaults),
            errors=errors,
        )

    @staticmethod
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return YealinkOptionsFlow()

    def _placeholders(self) -> dict[str, str]:
        return {
            "host": self._host or "",
            "model": self._model or "Yealink",
        }

    async def _async_validate_and_create(
        self,
        *,
        host: str,
        user_input: dict[str, Any],
        step_id: str,
        include_host: bool,
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        fingerprint, fingerprint_ok = _parse_fingerprint(
            user_input.get(CONF_TLS_FINGERPRINT)
        )
        if not fingerprint_ok:
            errors["base"] = "invalid_fingerprint"
        else:
            try:
                info = await self._async_validate(
                    host,
                    user_input[CONF_USERNAME],
                    user_input[CONF_PASSWORD],
                    user_input[CONF_VERIFY_TLS],
                    fingerprint,
                )
            except YealinkError as exc:
                errors["base"] = (
                    "invalid_auth" if is_wrong_password(exc) else "cannot_connect"
                )
            except Exception:  # noqa: BLE001 - show a generic error to the user
                _LOGGER.exception("Unexpected error while validating the phone")
                errors["base"] = "unknown"
            else:
                unique_id = resolve_unique_id(
                    info.get("wui.device.mac") or "",
                    self._dhcp_mac,
                    self._host or host,
                )
                await self.async_set_unique_id(unique_id)
                self._abort_if_unique_id_configured(updates={CONF_HOST: host})

                model = info.get("wui.device.phoneName") or self._model or "Yealink"
                title = (
                    model
                    if model.lower().startswith("yealink")
                    else f"Yealink {model}"
                )

                data: dict[str, Any] = {
                    CONF_HOST: host,
                    CONF_USERNAME: user_input[CONF_USERNAME],
                    CONF_PASSWORD: user_input[CONF_PASSWORD],
                    CONF_VERIFY_TLS: user_input[CONF_VERIFY_TLS],
                    CONF_WEBHOOK_ID: new_webhook_id(),
                }
                if fingerprint:
                    data[CONF_TLS_FINGERPRINT] = fingerprint

                return self.async_create_entry(
                    title=title,
                    data=data,
                    options={
                        CONF_SCAN_INTERVAL: user_input[CONF_SCAN_INTERVAL],
                        CONF_ENABLE_CALL_CONTROL: user_input[
                            CONF_ENABLE_CALL_CONTROL
                        ],
                        CONF_ENABLE_HEADSET: user_input[CONF_ENABLE_HEADSET],
                        CONF_SYSLOG_PORT: user_input[CONF_SYSLOG_PORT],
                        CONF_CONFIGURE_SYSLOG: user_input[CONF_CONFIGURE_SYSLOG],
                        CONF_ENABLE_RINGING: user_input[CONF_ENABLE_RINGING],
                    },
                )

        return self.async_show_form(
            step_id=step_id,
            data_schema=_settings_schema(
                include_host=include_host, defaults=user_input
            ),
            errors=errors,
            description_placeholders=self._placeholders(),
        )

    async def _async_validate(
        self,
        host: str,
        username: str,
        password: str,
        verify_tls: bool,
        fingerprint: str | None = None,
    ) -> dict[str, Any]:
        def _validate() -> dict[str, Any]:
            client = Yealink(
                host,
                username,
                password,
                verify_tls=verify_tls,
                cert_fingerprint=fingerprint,
                timeout=15.0,
            )
            client.login()
            return client.info(["wui.device"])

        return await self.hass.async_add_executor_job(_validate)


class YealinkOptionsFlow(OptionsFlow):
    """Options for an existing phone."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(_option_fields(dict(self.config_entry.options))),
        )
