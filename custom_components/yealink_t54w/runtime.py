"""Runtime objects for one configured phone."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry

from .api import Yealink
from .coordinator import YealinkCoordinator
from .syslog import SyslogReceiver


@dataclass
class YealinkRuntime:
    """Runtime objects for one configured phone."""

    entry: ConfigEntry
    client: Yealink
    coordinator: YealinkCoordinator
    syslog: SyslogReceiver | None
    previous_syslog: dict[str, str] | None
    previous_action_urls: dict[str, str] | None = None
    dial_number: str = ""
    local_ip: str | None = None
    action_uri_added: bool = False
