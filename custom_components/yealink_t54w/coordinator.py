"""Data update coordinator for the Yealink T5x integration."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import Yealink, YealinkError, is_auth_error, is_wrong_password
from .const import (
    ACCOUNT_REFRESH,
    CALLLOG_LIMIT,
    CALLLOG_REFRESH,
    DND_FIELD,
    DND_MODE_FIELD,
    FORWARD_CONFIG_PAGE,
    FORWARD_FIELDS,
    FORWARD_MODE_FIELD,
    FORWARD_MODES,
    HEADSET_REFRESH,
    as_bool,
    pick,
    scan_interval,
)
from .model import (
    PhoneData,
    account_by_id,
    account_config_field,
    call_state,
    dnd_write_fields,
    forward_read_fields,
    forward_write_fields,
    is_active_account,
    map_accounts,
    map_forward_settings,
    map_wifi,
    normalize_call_event,
    parse_call,
    phone_info,
    ringing_after_event,
    ringing_is_active,
)
from .syslog import SyslogReceiver

_LOGGER = logging.getLogger(__name__)


class YealinkCoordinator(DataUpdateCoordinator[PhoneData]):
    """Poll the phone and translate the raw API into a small snapshot."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: Yealink,
        syslog: SyslogReceiver | None,
    ) -> None:
        interval = scan_interval(entry.options)
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"Yealink {entry.title}",
            update_interval=timedelta(seconds=interval),
        )
        self.client = client
        self.syslog = syslog

        self._account_cache: list[dict[str, Any]] = []
        self._account_time = 0.0
        self._calls: list[dict[str, Any]] = []
        self._calllog_time = 0.0
        self._headset_cache: dict[str, Any] | None = None
        self._headset_time = 0.0
        self._poll_count = 0
        self._ringing_lock = threading.Lock()
        self._ringing_since: float | None = None
        self._call_event_listeners: list[Callable[[dict[str, Any]], None]] = []
        self._last_call_event: dict[str, Any] | None = None
        self._forwards: dict[str, dict[str, Any]] = {}

    # ------------------------------------------------------------------ update

    async def _async_update_data(self) -> PhoneData:
        try:
            return await self.hass.async_add_executor_job(self._fetch)
        except ConfigEntryAuthFailed:
            raise
        except YealinkError as exc:
            if is_wrong_password(exc):
                raise ConfigEntryAuthFailed(
                    "The phone rejected the stored credentials"
                ) from exc
            raise UpdateFailed(str(exc)) from exc
        except OSError as exc:
            raise UpdateFailed(f"transport error: {exc}") from exc

    def _fetch(self) -> PhoneData:
        try:
            return self._fetch_once()
        except YealinkError as exc:
            if not is_auth_error(exc):
                raise
            _LOGGER.info("Session expired, logging in again")
            self._relogin()
            return self._fetch_once()

    def _relogin(self) -> None:
        try:
            self.client.login()
        except YealinkError as exc:
            if is_wrong_password(exc):
                raise ConfigEntryAuthFailed(
                    "The phone rejected the stored credentials"
                ) from exc
            raise

    def _optional(self, func: Callable[[], Any], default: Any) -> Any:
        """Run an optional request; auth errors still abort the poll."""
        try:
            return func()
        except YealinkError as exc:
            if is_auth_error(exc):
                raise
            _LOGGER.debug("Optional phone request failed: %s", exc)
            return default

    def _fetch_once(self) -> PhoneData:
        now = time.time()

        info = self.client.info(["wui.device"])
        device = pick(info, "wui.device.")

        statuses = self._optional(self.client.account_status, {}) or {}
        if now - self._account_time > ACCOUNT_REFRESH:
            self._account_cache = self._optional(self.client.account_info, []) or []
            self._account_time = now

        accounts = map_accounts(self._account_cache, statuses)

        forwards = self._optional(
            lambda: self._read_forward_settings(accounts), None
        )
        if forwards is not None:
            self._forwards = forwards

        wifi = map_wifi(self._optional(self.client.wifi_status, {}) or {})

        if now - self._calllog_time > CALLLOG_REFRESH:
            calllog = self._optional(self.client.calllog, {}) or {}
            calls = calllog.get("calls") or []
            self._calls = [parse_call(call) for call in calls[:CALLLOG_LIMIT]]
            self._calllog_time = now

        headset = self._collect_headset(now)
        talking = as_bool(device.get("bTalking", False))
        with self._ringing_lock:
            if not ringing_is_active(self._ringing_since, now):
                self._ringing_since = None
            ringing = ringing_is_active(self._ringing_since, now)
        self._poll_count += 1

        return PhoneData(
            talking=talking,
            ringing=ringing,
            call_state=call_state(talking, ringing),
            phone=phone_info(device, self.client.host),
            accounts=accounts,
            wifi=wifi,
            headset=headset,
            last_call=self._calls[0] if self._calls else None,
            call_log=[dict(call) for call in self._calls],
            last_call_event=(
                dict(self._last_call_event) if self._last_call_event else None
            ),
            forwards={
                account_id: dict(settings)
                for account_id, settings in self._forwards.items()
            },
            polled_at=datetime.now(timezone.utc),
            poll_count=self._poll_count,
        )

    def async_add_call_event_listener(
        self, callback: Callable[[dict[str, Any]], None]
    ) -> Callable[[], None]:
        """Register a callback for normalized call events; return unsubscribe."""
        self._call_event_listeners.append(callback)

        def remove() -> None:
            if callback in self._call_event_listeners:
                self._call_event_listeners.remove(callback)

        return remove

    def async_handle_call_event(
        self, event: str, payload: Mapping[str, Any] | None = None
    ) -> None:
        """Apply a pushed Action URL call event and notify listeners at once."""
        normalized = normalize_call_event(
            {**(payload or {}), "event": event},
            received_at=datetime.now(timezone.utc),
        )
        if normalized is None:
            return
        self._last_call_event = dict(normalized)
        now = time.time()
        with self._ringing_lock:
            self._ringing_since = ringing_after_event(self._ringing_since, event, now)
            ringing = ringing_is_active(self._ringing_since, now)
        for callback in list(self._call_event_listeners):
            callback(normalized)
        data = self.data
        if data is None:
            return
        state = call_state(data.talking, ringing)
        if (
            data.ringing == ringing
            and data.call_state == state
            and data.last_call_event == normalized
        ):
            return
        self.async_set_updated_data(
            replace(
                data,
                ringing=ringing,
                call_state=state,
                last_call_event=normalized,
            )
        )

    # ------------------------------------------------------------ forward / DND

    def _read_forward_settings(
        self, accounts: list[dict[str, Any]]
    ) -> dict[str, dict[str, Any]]:
        """Read the FeaturesForward page and map it to per-account settings."""
        top_fields = [FORWARD_MODE_FIELD, DND_MODE_FIELD, DND_FIELD]
        for switch_field, target_field, delay_field in FORWARD_FIELDS.values():
            top_fields.append(switch_field)
            top_fields.append(target_field)
            if delay_field:
                top_fields.append(delay_field)
        raw = self.client.read_config(
            top_fields, page=FORWARD_CONFIG_PAGE
        ) or {}
        custom_forward = str(raw.get(FORWARD_MODE_FIELD) or "") == "1"
        custom_dnd = str(raw.get(DND_MODE_FIELD) or "") == "1"
        if custom_forward or custom_dnd:
            extra = forward_read_fields(
                accounts,
                custom_forward=custom_forward,
                custom_dnd=custom_dnd,
            )
            if extra:
                raw = {
                    **raw,
                    **(
                        self.client.read_config(
                            extra, page=FORWARD_CONFIG_PAGE
                        )
                        or {}
                    ),
                }
        return map_forward_settings(raw, accounts)

    def _require_active_account(self, account_id: str) -> dict[str, Any]:
        accounts = self.data.accounts if self.data is not None else []
        account = account_by_id(accounts, account_id)
        if account is None:
            raise YealinkError(f"Unknown SIP account: {account_id}")
        if not is_active_account(account):
            raise YealinkError(
                f"SIP account {account_id} is not active (not registered)"
            )
        return account

    def _verify_write(self, fields: dict[str, str], what: str) -> None:
        readback = self.client.read_config(
            list(fields), page=FORWARD_CONFIG_PAGE
        ) or {}
        mismatch = [
            key
            for key, expected in fields.items()
            if str(readback.get(key) or "") != expected
        ]
        if mismatch:
            raise YealinkError(
                f"Phone did not apply {what}: {', '.join(mismatch)}"
            )

    def _fallback_forwards_copy(
        self, account_id: str
    ) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
        forwards: dict[str, dict[str, Any]] = {}
        for key, value in self._forwards.items():
            entry = dict(value)
            for mode in FORWARD_MODES:
                if isinstance(entry.get(mode), dict):
                    entry[mode] = dict(entry[mode])
            forwards[key] = entry
        account = forwards.get(account_id)
        if account is None:
            accounts = self.data.accounts if self.data is not None else []
            account = map_forward_settings({}, accounts).get(account_id)
        if account is None:
            account = {
                "account_id": account_id,
                "active": True,
                "forward_mode": "phone",
                "dnd_mode": "phone",
                "dnd": False,
                "always": {"enabled": False, "target": ""},
                "busy": {"enabled": False, "target": ""},
                "no_answer": {"enabled": False, "target": "", "delay": 0},
            }
        else:
            account = dict(account)
            for mode in FORWARD_MODES:
                forward = account.get(mode)
                if isinstance(forward, dict):
                    account[mode] = dict(forward)
        forwards[account_id] = account
        return forwards, account

    def _fallback_dnd(
        self, account_id: str, enabled: bool, custom: bool
    ) -> dict[str, dict[str, Any]]:
        forwards, account = self._fallback_forwards_copy(account_id)
        account["dnd"] = bool(enabled)
        account["dnd_mode"] = "custom" if custom else "phone"
        return forwards

    def _fallback_forward(
        self,
        account_id: str,
        mode: str,
        custom: bool,
        *,
        enabled: bool | None,
        target: str | None,
        delay: int | None,
    ) -> dict[str, dict[str, Any]]:
        forwards, account = self._fallback_forwards_copy(account_id)
        account["forward_mode"] = "custom" if custom else "phone"
        forward = account.get(mode)
        if not isinstance(forward, dict):
            forward = {"enabled": False, "target": ""}
            if mode == "no_answer":
                forward["delay"] = 0
        if enabled is not None:
            forward["enabled"] = bool(enabled)
        if target is not None:
            forward["target"] = target
        if delay is not None:
            forward["delay"] = delay
        account[mode] = forward
        return forwards

    def _write_dnd(self, account_id: str, enabled: bool) -> dict[str, dict[str, Any]]:
        self._require_active_account(account_id)
        mode_raw = self.client.read_config(
            [DND_MODE_FIELD], page=FORWARD_CONFIG_PAGE
        ) or {}
        custom = str(mode_raw.get(DND_MODE_FIELD) or "") == "1"
        fields = dnd_write_fields(enabled, account_id, custom=custom)
        self.client.write_config(fields, page=FORWARD_CONFIG_PAGE)
        self._verify_write(fields, "DND setting")
        accounts = self.data.accounts if self.data is not None else []
        try:
            return self._read_forward_settings(accounts)
        except YealinkError as exc:
            _LOGGER.warning(
                "Could not refresh forward/DND settings after DND write: %s", exc
            )
            return self._fallback_dnd(account_id, enabled, custom)

    def _write_forward(
        self,
        account_id: str,
        mode: str,
        *,
        enabled: bool | None = None,
        target: str | None = None,
        delay: int | None = None,
    ) -> dict[str, dict[str, Any]]:
        self._require_active_account(account_id)
        if mode not in FORWARD_MODES:
            raise YealinkError(f"Unknown forward mode: {mode}")
        if enabled is None and target is None and delay is None:
            raise YealinkError("No call-forward setting supplied")
        delay_value: int | None = None
        if delay is not None:
            if mode != "no_answer":
                raise YealinkError(
                    "delay is only supported for no_answer forward"
                )
            try:
                delay_value = int(delay)
            except (TypeError, ValueError) as exc:
                raise YealinkError("Invalid forward delay") from exc
            if not 0 <= delay_value <= 120:
                raise YealinkError(
                    "Forward delay must be between 0 and 120 seconds"
                )
        target_value: str | None = None
        if target is not None:
            target_value = str(target).strip()
            if len(target_value) > 32:
                raise YealinkError(
                    "Forward target is longer than 32 characters"
                )
        mode_raw = self.client.read_config(
            [FORWARD_MODE_FIELD], page=FORWARD_CONFIG_PAGE
        ) or {}
        custom = str(mode_raw.get(FORWARD_MODE_FIELD) or "") == "1"
        switch_field, target_field, _ = FORWARD_FIELDS[mode]
        switch_key = (
            account_config_field(switch_field, account_id)
            if custom
            else switch_field
        )
        target_key = (
            account_config_field(target_field, account_id)
            if custom
            else target_field
        )
        current = self.client.read_config(
            [switch_key, target_key], page=FORWARD_CONFIG_PAGE
        ) or {}
        effective_target = (
            target_value
            if target_value is not None
            else str(current.get(target_key) or "")
        )
        effective_enabled = (
            enabled
            if enabled is not None
            else as_bool(current.get(switch_key))
        )
        if effective_enabled and not effective_target:
            raise YealinkError(
                "Forward target is required when enabling forwarding"
            )
        fields = forward_write_fields(
            mode,
            account_id,
            custom=custom,
            enabled=enabled,
            target=target_value,
            delay=delay_value,
        )
        self.client.write_config(fields, page=FORWARD_CONFIG_PAGE)
        self._verify_write(fields, "forward setting")
        accounts = self.data.accounts if self.data is not None else []
        try:
            return self._read_forward_settings(accounts)
        except YealinkError as exc:
            _LOGGER.warning(
                "Could not refresh forward/DND settings after forward write: %s",
                exc,
            )
            return self._fallback_forward(
                account_id,
                mode,
                custom,
                enabled=enabled,
                target=target_value,
                delay=delay_value,
            )

    def _apply_forward_snapshot(
        self, forwards: dict[str, dict[str, Any]]
    ) -> None:
        self._forwards = forwards
        data = self.data
        if data is None:
            return
        self.async_set_updated_data(
            replace(
                data,
                forwards={
                    account_id: dict(settings)
                    for account_id, settings in forwards.items()
                },
            )
        )

    async def async_set_dnd(self, account_id: str, enabled: bool) -> None:
        """Write one account's DND setting and update the snapshot."""
        forwards = await self.hass.async_add_executor_job(
            self._write_dnd, account_id, enabled
        )
        self._apply_forward_snapshot(forwards)

    async def async_set_call_forward(
        self,
        account_id: str,
        mode: str,
        *,
        enabled: bool | None = None,
        target: str | None = None,
        delay: int | None = None,
    ) -> None:
        """Write one account's call-forward setting and update the snapshot."""
        forwards = await self.hass.async_add_executor_job(
            lambda: self._write_forward(
                account_id,
                mode,
                enabled=enabled,
                target=target,
                delay=delay,
            )
        )
        self._apply_forward_snapshot(forwards)

    # ----------------------------------------------------------------- headset

    def _collect_headset(self, now: float) -> dict[str, Any] | None:
        """Ask the phone for its dongle status and read the resulting syslog line."""
        if self.syslog is None:
            return None
        if self._headset_time and now - self._headset_time < HEADSET_REFRESH:
            return dict(self._headset_cache) if self._headset_cache else None

        before = self.syslog.last_seq
        self._optional(self.client.dongle_status, None)
        deadline = time.time() + 0.5
        headset = None
        while time.time() < deadline:
            headset = self.syslog.headset_state(after=before)
            if headset is not None:
                break
            time.sleep(0.05)
        if headset is None:
            headset = self.syslog.headset_state()

        self._headset_cache = headset
        self._headset_time = now
        return dict(headset) if headset else None
