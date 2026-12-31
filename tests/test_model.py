"""Tests for the Home-Assistant-free response mapping."""

from __future__ import annotations

from datetime import datetime, timezone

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


def test_ringing_starts_on_an_incoming_event() -> None:
    assert model.ringing_after_event(None, "incoming", 100.0) == 100.0


def test_ringing_ends_on_call_end_events() -> None:
    for event in (
        "outgoing",
        "established",
        "terminated",
        "missed",
        "canceled",
        "busy_to_idle",
        "rejected",
    ):
        assert model.ringing_after_event(100.0, event, 105.0) is None


def test_unknown_events_keep_the_ringing_timestamp() -> None:
    assert model.ringing_after_event(100.0, "registered", 105.0) == 100.0


def test_ringing_expires_after_the_timeout() -> None:
    assert model.ringing_is_active(100.0, 159.0, timeout=60.0)
    assert not model.ringing_is_active(100.0, 160.0, timeout=60.0)
    assert not model.ringing_is_active(None, 100.0)


def test_call_state_prefers_talking_over_ringing() -> None:
    assert model.call_state(False, False) == "idle"
    assert model.call_state(False, True) == "ringing"
    assert model.call_state(True, True) == "in_call"
    assert model.call_state(True, False) == "in_call"


def test_parse_phone_mac_reads_the_yealink_user_agent() -> None:
    agent = "Yealink SIP-T54W 96.87.0.28 80:5E:0C:DE:42:1B"
    assert model.parse_phone_mac(agent) == "805e0cde421b"
    assert model.parse_phone_mac("curl/8.0") is None
    assert model.parse_phone_mac(None) is None


def test_push_source_is_trusted_by_ip() -> None:
    assert model.push_source_trusted("172.20.1.130", None, "172.20.1.130", set())
    assert not model.push_source_trusted("172.20.1.99", None, "172.20.1.130", set())


def test_push_source_is_trusted_by_mac_after_an_ip_change() -> None:
    agent = "Yealink SIP-T54W 96.87.0.28 80:5E:0C:DE:42:1B"
    assert model.push_source_trusted(
        "172.20.1.140", agent, "172.20.1.130", {"805e0cde421b"}
    )
    assert not model.push_source_trusted(
        "172.20.1.140", agent, "172.20.1.130", {"aabbccddeeff"}
    )


def test_push_source_is_trusted_by_mac_without_a_known_ip() -> None:
    agent = "Yealink SIP-T54W 96.87.0.28 80:5E:0C:DE:42:1B"
    assert model.push_source_trusted(
        "172.20.1.140", agent, None, {"805e0cde421b"}
    )


def test_find_call_for_redial_returns_the_latest_matching_call() -> None:
    calls = [
        {"direction": "Missed", "number": "100"},
        {"direction": "Dialed", "number": "200"},
        {"direction": "Dialed", "number": "300"},
    ]
    assert model.find_call_for_redial(calls, "any")["number"] == "100"
    assert model.find_call_for_redial(calls, "dialed")["number"] == "200"
    assert model.find_call_for_redial(calls, "received") is None
    received = calls + [{"direction": "Received", "number": "400"}]
    assert model.find_call_for_redial(received, "received")["number"] == "400"


def test_find_call_for_redial_skips_calls_without_a_number() -> None:
    calls = [
        {"direction": "Missed", "number": ""},
        {"direction": "Dialed", "number": "200"},
    ]
    assert model.find_call_for_redial(calls, "any")["number"] == "200"
    assert model.find_call_for_redial(calls, "missed") is None


def test_find_call_for_redial_returns_none_for_an_unknown_direction() -> None:
    calls = [{"direction": "Dialed", "number": "1"}]
    assert model.find_call_for_redial(calls, "x") is None


def test_normalize_call_event_maps_fields_and_falls_back_name() -> None:
    event = model.normalize_call_event(
        {
            "event": "incoming",
            "remote": "+491701234567",
            "display_remote": "",
            "local": "100",
            "call_id": "abc123",
        },
        received_at=datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc),
    )
    assert event == {
        "type": "incoming",
        "number": "+491701234567",
        "name": "+491701234567",
        "local": "100",
        "call_id": "abc123",
        "received_at": "2026-12-17T12:00:00+00:00",
    }


def test_normalize_call_event_rejects_unknown_or_missing_type() -> None:
    now = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)
    assert model.normalize_call_event({"event": ""}, received_at=now) is None
    assert model.normalize_call_event({"event": "nope"}, received_at=now) is None
    assert model.normalize_call_event({}, received_at=now) is None


def test_normalize_call_event_keeps_name_when_present() -> None:
    event = model.normalize_call_event(
        {"event": "missed", "remote": "100", "display_remote": "Alice"},
        received_at=datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc),
    )
    assert event["name"] == "Alice"


def test_call_event_types_contains_all_supported_events() -> None:
    assert model.CALL_EVENT_TYPES == (
        "incoming",
        "outgoing",
        "established",
        "terminated",
        "missed",
        "canceled",
        "busy_to_idle",
        "rejected",
    )


def test_is_active_account_requires_registered_flag() -> None:
    assert model.is_active_account({"id": "1", "registered": True}) is True
    assert model.is_active_account({"id": "2", "registered": False}) is False
    assert model.is_active_account({"id": "3"}) is False


def test_account_config_field_uses_the_web_ui_naming() -> None:
    assert (
        model.account_config_field("AlwaysForwardSwitch", "1")
        == "AccountAlwaysForwardSwitch.1"
    )
    assert (
        model.account_config_field("NoAnswerForwardDelayTime", "2")
        == "AccountNoAnswerForwardDelayTime.2"
    )


def test_forward_read_fields_includes_configured_accounts_and_modes() -> None:
    accounts = [{"id": "1", "registered": True}, {"id": "2", "registered": False}]
    fields = model.forward_read_fields(
        accounts, custom_forward=True, custom_dnd=False
    )
    assert "AccountAlwaysForwardSwitch.1" in fields
    assert "AccountNoAnswerForwardDelayTime.1" in fields
    assert "AccountAlwaysForwardSwitch.2" in fields
    assert "AccountDndStatus.1" not in fields
    assert fields.count("AccountAlwaysForwardSwitch.1") == 1


def test_map_forward_settings_uses_phone_fields_in_phone_mode() -> None:
    accounts = [{"id": "1", "registered": True}, {"id": "2", "registered": False}]
    raw = {
        "ForwardMode": "0",
        "DndMode": "0",
        "AlwaysForwardSwitch": "1",
        "AlwaysForwardTarget": "+49123",
        "BusyForwardSwitch": "0",
        "BusyForwardTarget": "100",
        "NoAnswerForwardSwitch": "1",
        "NoAnswerForwardTarget": "101",
        "NoAnswerForwardDelayTime": "18",
        "DndStatus": "1",
    }
    result = model.map_forward_settings(raw, accounts)
    assert result["1"]["active"] is True
    assert result["2"]["active"] is False
    assert result["1"]["forward_mode"] == "phone"
    assert result["1"]["always"] == {"enabled": True, "target": "+49123"}
    assert result["1"]["busy"] == {"enabled": False, "target": "100"}
    assert result["1"]["no_answer"] == {
        "enabled": True,
        "target": "101",
        "delay": 18,
    }
    assert result["1"]["dnd"] is True


def test_map_forward_settings_uses_account_fields_in_custom_mode() -> None:
    accounts = [{"id": "1", "registered": True}]
    raw = {
        "ForwardMode": "1",
        "DndMode": "1",
        "AccountAlwaysForwardSwitch.1": "1",
        "AccountAlwaysForwardTarget.1": "+49123",
        "AccountBusyForwardSwitch.1": "0",
        "AccountNoAnswerForwardSwitch.1": "1",
        "AccountNoAnswerForwardTarget.1": "101",
        "AccountNoAnswerForwardDelayTime.1": "12",
        "AccountDndStatus.1": "1",
    }
    result = model.map_forward_settings(raw, accounts)
    assert result["1"]["forward_mode"] == "custom"
    assert result["1"]["dnd_mode"] == "custom"
    assert result["1"]["always"] == {"enabled": True, "target": "+49123"}
    assert result["1"]["no_answer"]["delay"] == 12
    assert result["1"]["dnd"] is True


def test_map_forward_settings_handles_missing_values() -> None:
    accounts = [{"id": "1", "registered": True}]
    result = model.map_forward_settings({}, accounts)
    assert result["1"] == {
        "account_id": "1",
        "active": True,
        "forward_mode": "phone",
        "dnd_mode": "phone",
        "dnd": False,
        "always": {"enabled": False, "target": ""},
        "busy": {"enabled": False, "target": ""},
        "no_answer": {"enabled": False, "target": "", "delay": 0},
    }


def test_dnd_write_fields_build_correct_keys_and_values() -> None:
    assert model.dnd_write_fields(True, "1", custom=False) == {"DndStatus": "1"}
    assert model.dnd_write_fields(False, "1", custom=True) == {
        "AccountDndStatus.1": "0"
    }


def test_forward_write_fields_build_correct_keys_and_values() -> None:
    assert model.forward_write_fields(
        "no_answer", "2", custom=True, enabled=True, target="200", delay=24
    ) == {
        "AccountNoAnswerForwardSwitch.2": "1",
        "AccountNoAnswerForwardTarget.2": "200",
        "AccountNoAnswerForwardDelayTime.2": "24",
    }
    assert model.forward_write_fields(
        "busy", "1", custom=False, enabled=False
    ) == {"BusyForwardSwitch": "0"}


def test_forward_write_fields_omits_unset_values() -> None:
    assert model.forward_write_fields(
        "always", "1", custom=True, target="123"
    ) == {"AccountAlwaysForwardTarget.1": "123"}
