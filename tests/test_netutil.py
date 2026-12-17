"""Tests for the stdlib-only network helpers."""

from __future__ import annotations

from typing import Literal

import pytest
from component_loader import load_module

netutil = load_module("netutil")


class _FakeSocket:
    def __init__(self, address: str) -> None:
        self.address = address
        self.target: tuple[str, int] | None = None
        self.closed = False

    def __enter__(self) -> _FakeSocket:
        return self

    def __exit__(self, *args: object) -> Literal[False]:
        self.closed = True
        return False

    def connect(self, target: tuple[str, int]) -> None:
        self.target = target

    def getsockname(self) -> tuple[str, int]:
        return (self.address, 12345)


def test_normalize_host_strips_scheme_path_and_port() -> None:
    assert netutil.normalize_host("https://phone/") == "phone"
    assert netutil.normalize_host("https://phone:8443/") == "phone:8443"
    assert netutil.normalize_host(" 192.0.2.10 ") == "192.0.2.10"


def test_is_virtual_adapter_skips_containers_but_not_wifi() -> None:
    assert netutil.is_virtual_adapter("docker0")
    assert netutil.is_virtual_adapter("veth12ab")
    assert netutil.is_virtual_adapter("virbr0")
    assert netutil.is_virtual_adapter("lo")
    assert netutil.is_virtual_adapter("lo0")
    assert not netutil.is_virtual_adapter("wlo1")
    assert not netutil.is_virtual_adapter("eth0")


def test_networks_from_address_ignores_non_private_addresses() -> None:
    assert netutil.networks_from_address("8.8.8.8", 24) == []
    assert netutil.networks_from_address("not-an-ip", 24) == []
    assert netutil.networks_from_address("127.0.0.1", 8) == []


def test_networks_from_address_splits_small_prefixes_into_24s() -> None:
    assert [str(n) for n in netutil.networks_from_address("10.0.0.10", 22)] == [
        "10.0.0.0/24",
        "10.0.1.0/24",
        "10.0.2.0/24",
        "10.0.3.0/24",
    ]


def test_networks_from_address_caps_huge_prefixes() -> None:
    assert [str(n) for n in netutil.networks_from_address("10.0.0.10", 16)] == [
        "10.0.0.0/24"
    ]


def test_networks_from_address_uses_the_own_24_for_medium_prefixes() -> None:
    assert [str(n) for n in netutil.networks_from_address("192.0.2.10", 25)] == [
        "192.0.2.0/24"
    ]


def test_networks_from_address_defaults_to_24_for_unknown_prefix() -> None:
    assert [str(n) for n in netutil.networks_from_address("192.0.2.10", None)] == [
        "192.0.2.0/24"
    ]


def test_netmask_to_prefix() -> None:
    assert netutil.netmask_to_prefix("255.255.255.0") == 24
    assert netutil.netmask_to_prefix("255.255.0.0") == 16
    assert netutil.netmask_to_prefix(None) is None
    assert netutil.netmask_to_prefix("not-a-netmask") is None


def test_local_ip_for_host_uses_a_udp_route_lookup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _FakeSocket("192.0.2.5")
    monkeypatch.setattr(netutil.socket, "socket", lambda *args, **kwargs: fake)

    assert netutil.local_ip_for_host("phone", 443) == "192.0.2.5"
    assert fake.target == ("phone", 443)
    assert fake.closed


def test_local_ip_for_host_returns_none_when_the_route_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _FailingSocket(_FakeSocket):
        def connect(self, target: tuple[str, int]) -> None:
            raise OSError("unreachable")

    monkeypatch.setattr(
        netutil.socket, "socket", lambda *args, **kwargs: _FailingSocket("")
    )

    assert netutil.local_ip_for_host("phone", 443) is None
