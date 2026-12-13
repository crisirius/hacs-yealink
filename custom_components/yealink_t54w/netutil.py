"""Network helpers shared by setup, discovery and the config flow.

Everything here uses the standard library only, so it can be tested without
Home Assistant.  The config flow adds the Home Assistant adapter lookup on
top of these helpers.
"""

from __future__ import annotations

import ipaddress
import socket
import urllib.parse

#: How many /24 networks a single scan may cover.
MAX_SCAN_NETWORKS = 4

# Interfaces that normally do not lead to a phone on the LAN.
_VIRTUAL_ADAPTER_TOKENS = (
    "docker",
    "veth",
    "virbr",
    "br-",
    "vmnet",
    "vboxnet",
    "utun",
    "tap",
    "tun",
    "bridge",
)


def normalize_host(value: str) -> str:
    """Accept ``PHONE_HOST``, ``https://phone/`` and similar input."""
    host = value.strip()
    if "://" in host:
        parsed = urllib.parse.urlsplit(host)
        host = parsed.hostname or host
        try:
            if parsed.port:
                host = f"{host}:{parsed.port}"
        except ValueError:
            pass
    return host.rstrip("/")


def is_virtual_adapter(name: str) -> bool:
    lowered = name.lower()
    # Loopback is called ``lo`` on Linux and ``lo0`` on macOS.  Do not use a
    # plain substring match here, otherwise Wi-Fi names such as ``wlo1`` would
    # be skipped as well.
    if lowered == "lo" or (lowered.startswith("lo") and lowered[2:].isdigit()):
        return True
    return any(token in lowered for token in _VIRTUAL_ADAPTER_TOKENS)


def networks_from_address(
    address: str, prefix: int | None
) -> list[ipaddress.IPv4Network]:
    """Return the /24 networks worth scanning for one interface address."""
    try:
        ip = ipaddress.IPv4Address(address)
    except ValueError:
        return []

    if (
        ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_unspecified
        or not ip.is_private
    ):
        return []

    if prefix is None or not 0 <= prefix <= 32:
        prefix = 24

    if prefix < 24:
        if (1 << (24 - prefix)) > MAX_SCAN_NETWORKS:
            return [ipaddress.IPv4Network(f"{ip}/24", strict=False)]
        network = ipaddress.IPv4Network(f"{ip}/{prefix}", strict=False)
        return list(network.subnets(new_prefix=24))

    return [ipaddress.IPv4Network(f"{ip}/24", strict=False)]


def netmask_to_prefix(netmask: str | None) -> int | None:
    if not netmask:
        return None
    try:
        return ipaddress.IPv4Network(f"0.0.0.0/{netmask}").prefixlen
    except ValueError:
        return None


def local_ip_for_host(host: str, port: int = 443) -> str | None:
    """Return the local address this host uses to reach ``host``.

    A UDP ``connect`` does not send packets, it only selects a route.  This is
    the one implementation shared by the syslog setup, the Action URI allow
    list and the scan fallback.
    """
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect((host, port))
            return sock.getsockname()[0]
    except OSError:
        return None


def default_route_network() -> list[ipaddress.IPv4Network]:
    """Best-effort fallback when no adapter information is available."""
    address = local_ip_for_host("8.8.8.8", 80)
    if not address:
        return []
    return networks_from_address(address, 24)


def fallback_networks() -> list[ipaddress.IPv4Network]:
    """Read the interfaces with psutil when the network integration is absent."""
    try:
        import psutil
    except ImportError:
        return default_route_network()

    try:
        addresses = psutil.net_if_addrs()
    except Exception:  # noqa: BLE001 - optional dependency
        return default_route_network()

    networks: list[ipaddress.IPv4Network] = []
    for name, entries in addresses.items():
        if is_virtual_adapter(name):
            continue
        for entry in entries:
            if entry.family != socket.AF_INET:
                continue
            prefix = netmask_to_prefix(entry.netmask)
            networks.extend(networks_from_address(entry.address, prefix))

    return networks or default_route_network()
