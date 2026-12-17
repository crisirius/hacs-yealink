"""Tests for the vendored Yealink API client."""

from __future__ import annotations

from typing import Literal

import pytest
from component_loader import load_module

api = load_module("api")


class _FakeResponse:
    def __init__(self, body: bytes = b'{"ret":"ok","data":{}}') -> None:
        self._body = body

    def read(self, n: int = -1) -> bytes:
        if n is None or n < 0:
            return self._body
        return self._body[:n]

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *args: object) -> Literal[False]:
        return False


class _RecordingOpener:
    def __init__(
        self, body: bytes = b'{"ret":"ok","data":{}}', status: int = 200
    ) -> None:
        self.requests: list[object] = []
        self._body = body
        self._status = status

    def open(self, request: object, timeout: float | None = None) -> _FakeResponse:
        self.requests.append(request)
        if self._status >= 400:
            import urllib.error

            raise urllib.error.HTTPError(
                str(getattr(request, "full_url", "phone")),
                self._status,
                "error",
                {},  # type: ignore[arg-type]
                _BytesReader(self._body),  # type: ignore[arg-type]
            )
        return _FakeResponse(self._body)


class _BytesReader:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def read(self, n: int = -1) -> bytes:
        if n is None or n < 0:
            return self._body
        return self._body[:n]

    def close(self) -> None:
        return None


@pytest.mark.parametrize("method", ["reboot", "hangup"])
def test_bodyless_post_commands_send_an_empty_json_body(method: str) -> None:
    client = api.Yealink("phone")
    opener = _RecordingOpener()
    client._opener = opener

    getattr(client, method)()

    request = opener.requests[0]
    assert request.data == b"{}"  # type: ignore[attr-defined]


def test_html_response_is_rejected_instead_of_reported_as_success() -> None:
    client = api.Yealink("phone")
    client._opener = _RecordingOpener(body=b"<html><body>login</body></html>")

    with pytest.raises(api.YealinkError, match="invalid JSON"):
        client.info(["wui.device"])


def test_empty_response_is_still_treated_as_success() -> None:
    client = api.Yealink("phone")
    client._opener = _RecordingOpener(body=b"")

    assert client.reboot() == {}


def test_empty_body_with_an_error_status_is_rejected() -> None:
    client = api.Yealink("phone")
    client._opener = _RecordingOpener(body=b"", status=401)

    with pytest.raises(api.YealinkError, match="HTTP 401"):
        client.reboot()


def test_non_object_json_is_rejected() -> None:
    client = api.Yealink("phone")
    client._opener = _RecordingOpener(body=b"[]")

    with pytest.raises(api.YealinkError, match="invalid JSON"):
        client.info(["wui.device"])


def test_dongle_status_uses_the_dongle_endpoint() -> None:
    client = api.Yealink("phone")
    opener = _RecordingOpener()
    client._opener = opener

    client.dongle_status()

    request = opener.requests[0]
    assert "/api/common/donglestatus" in request.full_url  # type: ignore[attr-defined]
    assert "type=2" in request.full_url  # type: ignore[attr-defined]
    assert request.get_method() == "GET"  # type: ignore[attr-defined]
    assert request.data is None  # type: ignore[attr-defined]


def test_post_commands_send_the_csrf_token() -> None:
    client = api.Yealink("phone")
    client.csrf_token = "token"
    opener = _RecordingOpener()
    client._opener = opener

    client.reboot()

    request = opener.requests[0]
    assert request.get_header("X-csrftoken") == "token"  # type: ignore[attr-defined]


def test_rsa_key_handles_non_dict_error(monkeypatch: pytest.MonkeyPatch) -> None:
    client = api.Yealink("phone")

    def fail(*args: object, **kwargs: object) -> None:
        raise api.YealinkError("failed", error="not a dict")

    monkeypatch.setattr(client, "post", fail)

    with pytest.raises(api.YealinkError, match="could not obtain RSA public key"):
        client.rsa_key()


def test_is_auth_error_detects_expired_session() -> None:
    error = api.YealinkError("failed", error={"webStatus": "noauth"})
    assert api.is_auth_error(error)


def test_is_auth_error_detects_http_auth_failures() -> None:
    assert api.is_auth_error(api.YealinkError("GET /api failed: HTTP 401"))
    assert api.is_auth_error(api.YealinkError("GET /api failed: HTTP 403"))
    assert not api.is_auth_error(api.YealinkError("GET /api failed: HTTP 500"))


def test_is_auth_error_ignores_other_errors() -> None:
    assert not api.is_auth_error(api.YealinkError("failed", error={}))


def test_is_wrong_password_detects_rejection() -> None:
    error = api.YealinkError("failed", error={"msg": "Wrong password"})
    assert api.is_wrong_password(error)


def test_is_wrong_password_ignores_other_errors() -> None:
    assert not api.is_wrong_password(api.YealinkError("failed", error={"msg": "no"}))


def test_http_exception_is_wrapped_as_transport_error() -> None:
    import http.client

    class _BadOpener:
        def open(self, request: object, timeout: float | None = None) -> None:
            raise http.client.BadStatusLine("garbage")

    client = api.Yealink("phone")
    client._opener = _BadOpener()

    with pytest.raises(api.YealinkError, match="transport error"):
        client.info(["wui.device"])


def test_http_error_with_json_body_keeps_status_for_auth_detection() -> None:
    client = api.Yealink("phone")
    client._opener = _RecordingOpener(
        body=b'{"ret":"failed","error":{"msg":"session expired"}}', status=401
    )

    with pytest.raises(api.YealinkError, match="HTTP 401") as exc:
        client.info(["wui.device"])

    assert api.is_auth_error(exc.value)


def test_http_error_with_json_body_keeps_status_for_forbidden() -> None:
    client = api.Yealink("phone")
    client._opener = _RecordingOpener(
        body=b'{"ret":"failed","error":{"msg":"nope"}}', status=403
    )

    with pytest.raises(api.YealinkError, match="HTTP 403") as exc:
        client.reboot()

    assert api.is_auth_error(exc.value)


def test_login_rejects_junk_rsa_key_material() -> None:
    client = api.Yealink("phone", "admin", "secret")
    client.rsa_key = lambda: ("not-hex", "010001")

    with pytest.raises(api.YealinkError, match="RSA public key"):
        client.login()


def test_dial_encodes_the_number() -> None:
    client = api.Yealink("phone")
    opener = _RecordingOpener()
    client._opener = opener

    client.dial("+49 123/45", account="1")

    request = opener.requests[0]
    url = request.full_url  # type: ignore[attr-defined]
    assert "/api/contacts/dial?" in url
    assert "num=%2B49+123%2F45" in url
    assert "acc=1" in url
    assert "type=1" in url
    assert request.get_method() == "POST"  # type: ignore[attr-defined]
    assert request.data == b"{}"  # type: ignore[attr-defined]


def test_hangup_and_reboot_use_expected_endpoints() -> None:
    client = api.Yealink("phone")
    opener = _RecordingOpener()
    client._opener = opener

    client.hangup()
    client.reboot()

    hangup, reboot = opener.requests
    assert "/api/contacts/hangup?t=" in hangup.full_url  # type: ignore[attr-defined]
    assert "/api/contacts/hangup" in hangup.full_url  # type: ignore[attr-defined]
    assert hangup.get_method() == "POST"  # type: ignore[attr-defined]
    assert "/api/system/reboot" in reboot.full_url  # type: ignore[attr-defined]
    assert reboot.get_method() == "POST"  # type: ignore[attr-defined]


def test_ensure_action_uri_ip_adds_a_missing_ip() -> None:
    client = api.Yealink("phone")
    calls: list[dict[str, object]] = []

    client.read_config = lambda names, page=None: {"AURILimitIP": "192.0.2.1"}

    def _write(values: dict[str, object], page: str | None = None) -> dict[str, object]:
        calls.append(values)
        return {}

    client.write_config = _write

    assert client.ensure_action_uri_ip("192.0.2.5") is True
    assert calls == [{"AURILimitIP": "192.0.2.1,192.0.2.5"}]


def test_ensure_action_uri_ip_is_idempotent_and_respects_any() -> None:
    client = api.Yealink("phone")
    calls: list[dict[str, object]] = []
    def _write(values: dict[str, object], page: str | None = None) -> dict[str, object]:
        calls.append(values)
        return {}

    client.write_config = _write
    client.read_config = lambda names, page=None: {"AURILimitIP": "192.0.2.5"}
    assert client.ensure_action_uri_ip("192.0.2.5") is False

    client.read_config = lambda names, page=None: {"AURILimitIP": "any"}
    assert client.ensure_action_uri_ip("192.0.2.5") is False

    assert calls == []


def test_remove_action_uri_ip_removes_only_the_target_ip() -> None:
    client = api.Yealink("phone")
    calls: list[dict[str, object]] = []
    def _write(values: dict[str, object], page: str | None = None) -> dict[str, object]:
        calls.append(values)
        return {}

    client.write_config = _write
    client.read_config = lambda names, page=None: {
        "AURILimitIP": "192.0.2.1, 192.0.2.5,192.0.2.9"
    }
    assert client.remove_action_uri_ip("192.0.2.5") is True
    assert calls == [{"AURILimitIP": "192.0.2.1,192.0.2.9"}]

    calls.clear()
    client.read_config = lambda names, page=None: {"AURILimitIP": "192.0.2.1"}
    assert client.remove_action_uri_ip("192.0.2.5") is False
    assert calls == []


def test_oversized_response_is_rejected() -> None:
    client = api.Yealink("phone")
    client._opener = _RecordingOpener(body=b"{" + b"a" * 70000)

    with pytest.raises(api.YealinkError, match="too large"):
        client.info(["wui.device"])


def test_normalize_fingerprint_accepts_separators_and_case() -> None:
    raw = "AB:" * 31 + "AB"
    assert api.normalize_fingerprint(raw) == "ab" * 32
    assert api.normalize_fingerprint("-".join(["cd"] * 32)) == "cd" * 32
    assert api.normalize_fingerprint(" ".join(["EF"] * 32)) == "ef" * 32


def test_normalize_fingerprint_rejects_invalid_values() -> None:
    assert api.normalize_fingerprint("") is None
    assert api.normalize_fingerprint("not-a-fingerprint") is None
    assert api.normalize_fingerprint("ab" * 31) is None
    assert api.normalize_fingerprint("zz" * 32) is None


def test_fingerprint_matches_the_certificate_digest() -> None:
    import hashlib

    certificate = b"der-certificate-bytes"
    digest = hashlib.sha256(certificate).hexdigest()
    assert api.fingerprint_matches(certificate, digest)
    assert api.fingerprint_matches(certificate, digest.upper())
    assert not api.fingerprint_matches(certificate, "00" * 32)


def test_client_rejects_an_invalid_certificate_fingerprint() -> None:
    with pytest.raises(api.YealinkError):
        api.Yealink("phone", cert_fingerprint="nope")


def test_client_normalizes_the_certificate_fingerprint() -> None:
    client = api.Yealink("phone", cert_fingerprint="AB:" * 31 + "AB")

    assert client.cert_fingerprint == "ab" * 32
