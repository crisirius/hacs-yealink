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
    HEADSET_REFRESH,
    as_bool,
    pick,
    scan_interval,
)
from .model import (
    PhoneData,
    call_state,
    map_accounts,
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
