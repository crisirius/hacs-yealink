"""Tests for the Home-Assistant-free response mapping."""

from __future__ import annotations

from component_loader import load_module

model = load_module("model")


def test_parse_call_maps_yealink_field_names() -> None:
    call = model.parse_call(
        {
            "type": "3",
            "remote_name": "+491701234567",
            "remote_display": "Jane Doe",
            "datetime": "2026-12-13 10:00:00",
            "duration": "00:01:23",
            "local_name": "+4930123456",
            "local_server": "sip.example.com",
        }
    )

    assert call == {
        "direction": "Missed",
        "name": "Jane Doe",
        "number": "+491701234567",
        "time": "2026-12-13 10:00:00",
        "duration": "00:01:23",
        "local": "+4930123456",
        "local_server": "sip.example.com",
    }


def test_parse_call_falls_back_to_the_number_and_unknown_direction() -> None:
    call = model.parse_call({"type": "99", "remote_name": "100"})

    assert call["direction"] == "Unknown"
    assert call["name"] == "100"
    assert call["time"] == ""
    assert call["duration"] == ""


def test_map_accounts_merges_status_and_skips_empty_accounts() -> None:
    accounts = model.map_accounts(
        [
            {
                "id": "1",
                "label": "Office",
                "userName": "+4930123456",
                "sipServer": "sip.example.com",
                "status": "0",
            },
            {"id": "2", "userName": "", "label": "Unused"},
        ],
        {"1": "2"},
    )

    assert accounts == [
        {
            "id": "1",
            "label": "Office",
            "number": "+4930123456",
            "server": "sip.example.com",
            "status": "2",
            "status_text": "Registered",
            "registered": True,
        }
    ]


def test_map_accounts_uses_display_name_and_live_status() -> None:
    accounts = model.map_accounts(
        [{"id": 3, "displayName": "Home", "userName": "100", "status": "1"}],
        {},
    )

    assert accounts[0]["label"] == "Home"
    assert accounts[0]["status_text"] == "Registering"
    assert accounts[0]["registered"] is False


def test_map_wifi_reports_signal_percent_only_when_connected() -> None:
    connected = model.map_wifi(
        {"constatus": "1", "ssid": "LAN", "signal": "60", "channel": "6"}
    )
    disconnected = model.map_wifi({"constatus": "0", "ssid": "LAN", "signal": "60"})

    assert connected["connected"] is True
    assert connected["ssid"] == "LAN"
    assert connected["signal"] == 60
    assert connected["signal_percent"] == 100
    assert disconnected["connected"] is False
    assert disconnected["ssid"] == ""
    assert disconnected["signal_percent"] is None


def test_map_wifi_clamps_signal_percent() -> None:
    assert model.map_wifi({"constatus": "1", "signal": "40"})["signal_percent"] == 100
    assert model.map_wifi({"constatus": "1", "signal": "2"})["signal_percent"] == 50
    assert model.map_wifi({"constatus": "1", "signal": "junk"})["signal_percent"] == 0


def test_phone_info_uses_defaults_and_the_configured_host() -> None:
    assert model.phone_info({}, "phone.local") == {
        "name": "Yealink",
        "firmware": "",
        "hardware": "",
        "mac": "",
        "ip": "phone.local",
    }

    info = model.phone_info(
        {"phoneName": "Desk", "firmware": "96.87.0.15", "mac": "80:5E:C0:00:00:01"},
        "192.0.2.10",
    )
    assert info["name"] == "Desk"
    assert info["firmware"] == "96.87.0.15"
    assert info["mac"] == "80:5E:C0:00:00:01"


def test_account_by_id_matches_by_string_id_and_handles_missing() -> None:
    accounts = [{"id": "1", "number": "100"}, {"id": 2, "number": "200"}]

    assert model.account_by_id(accounts, "2") == {"id": 2, "number": "200"}
    assert model.account_by_id(accounts, 1) == {"id": "1", "number": "100"}
    assert model.account_by_id(accounts, "9") is None


def test_new_accounts_returns_only_ids_not_seen_before() -> None:
    accounts = [{"id": "1"}, {"id": "2"}, {"id": "2"}]

    assert model.new_accounts(accounts, set()) == [{"id": "1"}, {"id": "2"}]
    assert model.new_accounts(accounts, {"1"}) == [{"id": "2"}]
    assert model.new_accounts(accounts, {"1", "2"}) == []


def test_new_accounts_updates_the_seen_set() -> None:
    seen: set[str] = {"1"}

    model.new_accounts([{"id": "1"}, {"id": "2"}], seen)

    assert seen == {"1", "2"}
