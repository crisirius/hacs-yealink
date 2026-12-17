"""Tests for pure helpers in const.py."""

from __future__ import annotations

from component_loader import load_module

const = load_module("const")


def test_call_control_is_enabled_by_default() -> None:
    assert const.call_control_enabled({})


def test_call_control_can_be_enabled() -> None:
    assert const.call_control_enabled({"enable_call_control": True})


def test_call_control_can_be_disabled() -> None:
    assert not const.call_control_enabled({"enable_call_control": False})


def test_as_int_parses_numbers() -> None:
    assert const.as_int("42") == 42
    assert const.as_int(7) == 7


def test_as_int_falls_back_for_invalid_values() -> None:
    assert const.as_int(None) == 0
    assert const.as_int("") == 0
    assert const.as_int("n/a") == 0
    assert const.as_int("3.5") == 0


def test_as_int_uses_custom_default() -> None:
    assert const.as_int("n/a", default=-1) == -1


def test_resolve_unique_id_prefers_the_mac() -> None:
    assert (
        const.resolve_unique_id(
            "80:5E:0C:12:34:56", "aa:bb:cc:dd:ee:ff", "phone.local"
        )
        == "805e0c123456"
    )


def test_resolve_unique_id_falls_back_to_the_dhcp_mac() -> None:
    assert (
        const.resolve_unique_id("not-a-mac", "AA:BB:CC:DD:EE:FF", "phone.local")
        == "aabbccddeeff"
    )


def test_resolve_unique_id_falls_back_to_the_host() -> None:
    assert (
        const.resolve_unique_id("not-a-mac", "also:not:a:mac", "PHONE.local")
        == "phone.local"
    )


def test_scan_interval_uses_the_default_for_missing_or_junk_values() -> None:
    assert const.scan_interval({}) == const.DEFAULT_SCAN_INTERVAL
    assert const.scan_interval({"scan_interval": "junk"}) == const.DEFAULT_SCAN_INTERVAL


def test_scan_interval_accepts_numeric_strings() -> None:
    assert const.scan_interval({"scan_interval": "45"}) == 45


def test_scan_interval_clamps_to_the_form_range() -> None:
    assert const.scan_interval({"scan_interval": 1}) == const.MIN_SCAN_INTERVAL
    assert const.scan_interval({"scan_interval": 5000}) == const.MAX_SCAN_INTERVAL


def test_syslog_port_uses_the_default_for_missing_or_junk_values() -> None:
    assert const.syslog_port({}) == const.DEFAULT_SYSLOG_PORT
    assert const.syslog_port({"syslog_port": "n/a"}) == const.DEFAULT_SYSLOG_PORT


def test_syslog_port_clamps_to_the_valid_range() -> None:
    assert const.syslog_port({"syslog_port": 80}) == const.MIN_SYSLOG_PORT
    assert const.syslog_port({"syslog_port": 70000}) == const.MAX_SYSLOG_PORT
    assert const.syslog_port({"syslog_port": "5515"}) == 5515


def test_known_macs_merges_the_unique_id_and_the_stored_values() -> None:
    macs = const.known_macs(
        "80:5E:0C:DE:42:1B", {"known_macs": ["80-5E-0C-E0-FB-73"]}
    )
    assert macs == {"805e0cde421b", "805e0ce0fb73"}


def test_known_macs_ignores_values_that_are_not_macs() -> None:
    assert const.known_macs("172.20.1.130", {"known_macs": ["junk", 42]}) == set()


def test_known_macs_handles_missing_stored_values() -> None:
    assert const.known_macs(None, {}) == set()


def test_discovery_target_matches_the_entry_mac_regardless_of_the_host() -> None:
    entries = [("805e0cde421b", {"host": "172.20.1.130"})]
    assert const.discovery_target("80:5E:0C:DE:42:1B", "172.20.1.140", entries) == 0


def test_discovery_target_falls_back_to_the_host() -> None:
    entries = [("805e0cde421b", {"host": "172.20.1.130"})]
    assert const.discovery_target("80:5E:0C:E0:FB:73", "172.20.1.130", entries) == 0


def test_discovery_target_uses_a_learned_mac_after_an_ip_change() -> None:
    entries = [
        ("805e0cde421b", {"host": "172.20.1.130", "known_macs": ["805e0ce0fb73"]})
    ]
    assert const.discovery_target("80:5E:0C:E0:FB:73", "172.20.1.140", entries) == 0


def test_discovery_target_prefers_a_mac_match_over_a_host_match() -> None:
    entries = [
        ("805e0cde421b", {"host": "172.20.1.130"}),
        ("aabbccddeeff", {"host": "172.20.1.140"}),
    ]
    assert const.discovery_target("80:5E:0C:DE:42:1B", "172.20.1.140", entries) == 0


def test_discovery_target_returns_none_for_a_second_phone() -> None:
    entries = [("805e0cde421b", {"host": "172.20.1.130"})]
    assert const.discovery_target("24:9A:D8:12:34:56", "172.20.1.131", entries) is None


def test_discovery_target_ignores_the_host_case() -> None:
    entries = [("phone.local", {"host": "PHONE.local"})]
    assert const.discovery_target("24:9A:D8:12:34:56", "phone.local", entries) == 0


def test_with_known_mac_records_the_mac_and_updates_the_host() -> None:
    updated = const.with_known_mac(
        {"host": "172.20.1.130", "username": "admin"},
        "172.20.1.140",
        "80:5E:0C:E0:FB:73",
    )
    assert updated["host"] == "172.20.1.140"
    assert updated["known_macs"] == ["805e0ce0fb73"]
    assert updated["username"] == "admin"


def test_with_known_mac_does_not_duplicate_a_stored_mac() -> None:
    data = {"host": "172.20.1.130", "known_macs": ["805e0ce0fb73"]}
    updated = const.with_known_mac(data, "172.20.1.130", "80-5E-0C-E0-FB-73")
    assert updated["known_macs"] == ["805e0ce0fb73"]


def test_with_known_mac_skips_values_that_are_not_macs() -> None:
    updated = const.with_known_mac({"host": "172.20.1.130"}, "172.20.1.130", "junk")
    assert "known_macs" not in updated
    assert updated["host"] == "172.20.1.130"


def test_migrated_entry_data_normalises_stored_macs() -> None:
    migrated = const.migrated_entry_data(
        {
            "host": "172.20.1.130",
            "known_macs": ["80-5E-0C-E0-FB-73", "junk", "80:5e:0c:e0:fb:73"],
        }
    )
    assert migrated["known_macs"] == ["805e0ce0fb73"]
    assert migrated["host"] == "172.20.1.130"


def test_migrated_entry_data_adds_a_webhook_id() -> None:
    migrated = const.migrated_entry_data({"host": "172.20.1.130"})
    assert len(migrated["webhook_id"]) == 64
    assert int(migrated["webhook_id"], 16) >= 0


def test_migrated_entry_data_keeps_an_existing_webhook_id() -> None:
    migrated = const.migrated_entry_data({"webhook_id": "abc"})
    assert migrated["webhook_id"] == "abc"


def test_migrated_entry_data_drops_an_empty_webhook_id() -> None:
    migrated = const.migrated_entry_data({"webhook_id": ""})
    assert len(migrated["webhook_id"]) == 64
