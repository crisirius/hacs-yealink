"""Tests for the vendored Yealink API client."""

from __future__ import annotations

import pytest
from component_loader import load_module

api = load_module("api")


class _FakeResponse:
    def __init__(self, body: bytes = b'{"ret":"ok","data":{}}') -> None:
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *args: object) -> bool:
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
                {},
                _BytesReader(self._body),
            )
        return _FakeResponse(self._body)


class _BytesReader:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def read(self) -> bytes:
        return self._body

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
