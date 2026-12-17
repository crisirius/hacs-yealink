"""Minimal client for the Yealink T5x web API (T54W tested).

The phone's web UI is a Vue app that talks to a JSON API under ``/api/``.
Login passwords are RSA-encrypted client-side (PKCS#1 v1.5, hex, prefixed
with ``__WUI_ENC__:``).  This module reimplements that flow with the Python
standard library only, so the integration has no extra requirements.

This file started as a copy of the standalone ``yealink`` toolset and was
trimmed to the endpoints the integration actually uses.  Keep the protocol
handling (RSA login, CSRF token, request framing) in sync with that toolset.
"""

from __future__ import annotations

import hashlib
import hmac
import http.client
import http.cookiejar
import json
import random
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

# A phone response is a small JSON object.  Cap reads so a broken/proxied
# endpoint cannot make us buffer an unbounded body.
_MAX_RESPONSE_BYTES = 65536


class YealinkError(RuntimeError):
    """Raised when the phone returns ``ret != ok`` or a transport error occurs."""

    def __init__(self, message: str, error: Any = None):
        super().__init__(message)
        self.error = error


def is_auth_error(exc: YealinkError) -> bool:
    """Return True when the phone reports an expired/invalid session."""
    if isinstance(exc.error, dict) and exc.error.get("webStatus") == "noauth":
        return True
    # Some endpoints answer with an empty 401/403 body instead of the
    # ``webStatus`` JSON.  Treat those as expired sessions as well, so the
    # coordinator retries the login once before giving up.
    message = str(exc)
    return "HTTP 401" in message or "HTTP 403" in message


def is_wrong_password(exc: YealinkError) -> bool:
    """Return True when the phone rejected the credentials themselves."""
    if not isinstance(exc.error, dict):
        return False
    message = " ".join(
        str(exc.error.get(key) or "") for key in ("msg", "ret", "error")
    ).lower()
    return "password" in message and ("wrong" in message or "invalid" in message)


def _rsa_encrypt(message: str, n_hex: str, e_hex: str) -> str:
    """PKCS#1 v1.5 encryption, matching the phone's bundled RSAKey.

    The firmware uses the raw RSAKey class (not the JSEncrypt wrapper), so
    ``encrypt()`` returns a hex string rather than base64.
    """
    try:
        n = int(n_hex, 16)
        e = int(e_hex, 16)
    except (TypeError, ValueError) as exc:
        raise YealinkError(
            "could not use RSA public key: invalid key material"
        ) from exc

    k = (n.bit_length() + 7) // 8
    msg = message.encode("utf-8")
    ps_len = k - 3 - len(msg)
    if ps_len < 8:
        raise YealinkError("could not use RSA public key: key is too small")
    rng = random.SystemRandom()
    ps = bytes(rng.randrange(1, 256) for _ in range(ps_len))
    em = b"\x00\x02" + ps + b"\x00" + msg
    cipher = pow(int.from_bytes(em, "big"), e, n)
    return cipher.to_bytes(k, "big").hex()


def normalize_fingerprint(value: str | None) -> str | None:
    """Return a lowercase SHA-256 fingerprint without separators, or None."""
    if not value:
        return None
    cleaned = re.sub(r"[\s:\-]", "", value.strip().lower())
    if not re.fullmatch(r"[0-9a-f]{64}", cleaned):
        return None
    return cleaned


def fingerprint_matches(certificate: bytes, expected: str) -> bool:
    """Compare a DER certificate with a SHA-256 fingerprint."""
    normalized = normalize_fingerprint(expected)
    if normalized is None or not certificate:
        return False
    digest = hashlib.sha256(certificate).hexdigest()
    return hmac.compare_digest(digest, normalized)


class _FingerprintHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, host: str, *, fingerprint: str, **kwargs: Any) -> None:
        super().__init__(host, **kwargs)
        self._fingerprint = fingerprint

    def connect(self) -> None:
        super().connect()
        cert = self.sock.getpeercert(binary_form=True)
        if not cert or not fingerprint_matches(cert, self._fingerprint):
            self.sock.close()
            raise ssl.SSLCertVerificationError(
                "phone certificate does not match the configured fingerprint"
            )


class _FingerprintHTTPSHandler(urllib.request.HTTPSHandler):
    def __init__(self, context: ssl.SSLContext, fingerprint: str) -> None:
        super().__init__(context=context)
        self._fp_context = context
        self._fingerprint = fingerprint

    def https_open(self, req: urllib.request.Request) -> Any:
        return self.do_open(
            lambda host, **kwargs: _FingerprintHTTPSConnection(
                host, fingerprint=self._fingerprint, **kwargs
            ),
            req,
            context=self._fp_context,
            check_hostname=None,
        )


class Yealink:
    def __init__(
        self,
        host: str,
        username: str | None = None,
        password: str | None = None,
        *,
        scheme: str = "https",
        timeout: float = 10.0,
        verify_tls: bool = False,
        cert_fingerprint: str | None = None,
    ):
        self.host = host
        self.username = username
        self.password = password
        self.base = f"{scheme}://{host}"
        self.timeout = timeout

        self.verify_tls = verify_tls
        if cert_fingerprint:
            normalized = normalize_fingerprint(cert_fingerprint)
            if normalized is None:
                raise YealinkError("invalid TLS certificate fingerprint")
            self.cert_fingerprint: str | None = normalized
        else:
            self.cert_fingerprint = None
        self.csrf_token: str | None = None
        self._jar = http.cookiejar.CookieJar()
        # Built lazily: creating the SSL context reads the CA bundle from disk,
        # which blocks and must not happen on the event loop.
        self._opener: urllib.request.OpenerDirector | None = None

    def _get_opener(self) -> urllib.request.OpenerDirector:
        """Return the HTTP opener, creating it on first use."""
        if self._opener is None:
            ctx = ssl.create_default_context()
            if self.cert_fingerprint:
                # The phone uses a self-signed certificate, so the exact
                # certificate is pinned instead of trusting any CA.
                ctx.check_hostname = False
                ctx.verify_mode = ssl.CERT_NONE
                handler: urllib.request.HTTPSHandler = _FingerprintHTTPSHandler(
                    ctx, self.cert_fingerprint
                )
            else:
                if not self.verify_tls:
                    ctx.check_hostname = False
                    ctx.verify_mode = ssl.CERT_NONE
                handler = urllib.request.HTTPSHandler(context=ctx)
            self._opener = urllib.request.build_opener(
                handler,
                urllib.request.HTTPCookieProcessor(self._jar),
            )
        return self._opener

    # ---------------------------------------------------------------- low level

    def _cookie(self, name: str) -> str | None:
        for cookie in self._jar:
            if cookie.name == name:
                return cookie.value
        return None

    def _request(
        self, method: str, path: str, data: Any = None, *, form: bool = False
    ) -> Any:
        url = path if path.startswith("http") else self.base + path
        sep = "&" if "?" in url else "?"
        url = f"{url}{sep}t={random.randrange(1 << 31)}"

        body = None
        headers = {"Accept": "application/json"}
        if data is not None:
            if form:
                if isinstance(data, dict):
                    body = urllib.parse.urlencode(data).encode()
                elif isinstance(data, str):
                    body = data.encode()
                else:
                    body = bytes(data)
                headers["Content-Type"] = "application/x-www-form-urlencoded"
            else:
                body = json.dumps(data).encode()
                headers["Content-Type"] = "application/json;charset=utf-8"
            token = self.csrf_token or self._cookie("csrftoken")
            if token:
                headers["X-CSRFToken"] = token

        req = urllib.request.Request(url, data=body, headers=headers, method=method)
        status = 200
        try:
            with self._get_opener().open(req, timeout=self.timeout) as resp:
                raw_bytes = resp.read(_MAX_RESPONSE_BYTES + 1)
        except urllib.error.HTTPError as exc:
            status = exc.code
            raw_bytes = exc.read(_MAX_RESPONSE_BYTES + 1)
        except (urllib.error.URLError, http.client.HTTPException, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            raise YealinkError(f"transport error: {reason}") from exc

        if len(raw_bytes) > _MAX_RESPONSE_BYTES:
            raise YealinkError(f"{method} {path} failed: response too large")
        raw = raw_bytes.decode("utf-8", "replace")

        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            # Some endpoints answer with an empty body on success.  Anything
            # else (an HTML login page, a proxy error page) must not be
            # mistaken for a successful JSON response.
            if not raw.strip() and status < 400:
                return {}
            if not raw.strip():
                raise YealinkError(
                    f"{method} {path} failed: HTTP {status}"
                ) from None
            raise YealinkError(
                f"{method} {path} failed: invalid JSON response (HTTP {status})"
            ) from None

        if not isinstance(payload, dict):
            raise YealinkError(
                f"{method} {path} failed: invalid JSON response (HTTP {status})"
            )

        ret = payload.get("ret")
        if ret in ("ok", "true", True):
            if status >= 400:
                raise YealinkError(f"{method} {path} failed: HTTP {status}")
            return payload.get("data", payload)
        detail = payload.get("ret")
        error = payload.get("error", payload)
        if status >= 400:
            detail = f"HTTP {status}: {detail}"
        raise YealinkError(f"{method} {path} failed: {detail}", error=error)

    def get(self, path: str) -> Any:
        return self._request("GET", path)

    def post(self, path: str, data: Any = None) -> Any:
        """POST a JSON body (what axios does for plain objects)."""
        return self._request("POST", path, data)

    def post_form(self, path: str, data: Any = None) -> Any:
        """POST an application/x-www-form-urlencoded body (used by login)."""
        return self._request("POST", path, data, form=True)

    # ------------------------------------------------------------------- auth

    def rsa_key(self) -> tuple[str, str]:
        """Fetch the per-boot RSA public key (works without login)."""
        try:
            data = self.post(
                "/api/common/info", {"idlist": ["wui.common.rsaN", "wui.common.rsaE"]}
            )
        except YealinkError as exc:
            # The phone returns ret=failed/noauth but still includes the key.
            data = exc.error or {}
        if not isinstance(data, dict):
            data = {}
        n = data.get("rsaN") or data.get("wui.common.rsaN")
        e = data.get("rsaE") or data.get("wui.common.rsaE")
        if not n or not e:
            raise YealinkError("could not obtain RSA public key", error=data)
        return n, e

    def login(self, username: str | None = None, password: str | None = None) -> dict:
        self.username = username or self.username
        self.password = password or self.password
        if not self.username or self.password is None:
            raise ValueError("username and password are required")

        n, e = self.rsa_key()
        encrypted = "__WUI_ENC__:" + _rsa_encrypt(self.password, n, e)
        result = self.post_form(
            "/api/auth/login", {"username": self.username, "pwd": encrypted}
        )
        self._load_token()
        return result

    def _load_token(self) -> None:
        """Read the CSRF token the web UI sends as ``X-CSRFToken``.

        Request the single key instead of all of ``wui.common``: the full
        group makes the phone log a spurious ``check passwd err``.
        """
        try:
            data = self.post("/api/common/info", {"idlist": ["wui.common.token"]})
        except YealinkError:
            return
        self.csrf_token = data.get("wui.common.token") or None

    # --------------------------------------------------------------- read API

    def info(self, idlist: list[str] | None = None) -> dict:
        """Flat basic-info dict.

        Defaults to ``wui.device.*`` only.  Requesting the whole ``wui`` group
        makes the phone log ``check passwd err`` on every call, because it
        includes the password-related ``wui.common`` fields.
        """
        data = self.post("/api/common/info", {"idlist": idlist or ["wui.device"]})
        return data

    def account_status(self) -> dict:
        return self.get("/api/account/status")

    def account_info(self) -> list[dict[str, Any]]:
        return self.get("/api/account/info")

    def calllog(self) -> dict:
        return self.get("/api/contacts/calllog")

    def wifi_status(self) -> dict:
        return self.get("/api/device/wifiinfo")

    def dongle_status(self) -> dict:
        """Ask the phone to emit its Bluetooth dongle state via syslog."""
        return self.get("/api/common/donglestatus?type=2")

    # ------------------------------------------------------------ config (inner)

    def read_config(self, names: list[str], page: str | None = None) -> dict:
        """Read config values.  ``page`` is required by the phone for some keys."""
        path = "/api/inner/readconfig"
        if page:
            path += f"?p={page}"
        data = self.post(path, {"formData": list(names)})
        return (data or {}).get("formData") or {}

    def write_config(self, values: dict, page: str | None = None) -> dict:
        path = "/api/inner/writeconfig"
        if page:
            path += f"?p={page}"
        return self.post(path, {"formData": values})

    def action_uri_allow_list(self) -> list[str]:
        """IPs allowed to trigger Action URIs (Features > Remote Control)."""
        value = self.read_config(["AURILimitIP"], page="FeaturesRemoteControl").get(
            "AURILimitIP"
        )
        if not value:
            return []
        return [part.strip() for part in str(value).split(",") if part.strip()]

    def ensure_action_uri_ip(self, ip: str) -> bool:
        """Add ``ip`` to the Action URI allow list.  Returns True if it was added."""
        allowed = self.action_uri_allow_list()
        if "any" in (entry.lower() for entry in allowed) or ip in allowed:
            return False
        allowed.append(ip)
        self.write_config(
            {"AURILimitIP": ",".join(allowed)}, page="FeaturesRemoteControl"
        )
        return True

    def remove_action_uri_ip(self, ip: str) -> bool:
        """Drop ``ip`` from the Action URI allow list again.

        Returns True when the list was changed.  ``any`` is left untouched.
        """
        allowed = self.action_uri_allow_list()
        if ip not in allowed:
            return False
        allowed.remove(ip)
        self.write_config(
            {"AURILimitIP": ",".join(allowed)}, page="FeaturesRemoteControl"
        )
        return True

    # -------------------------------------------------------------- call control

    #: dial type masks used by the web UI
    DIAL_NORMAL = "0"
    DIAL_MANUAL = "1"
    DIAL_DIRECTORY = "3"
    DIAL_HISTORY_DIALED = "16"
    DIAL_HISTORY_MISSED = "17"
    DIAL_HISTORY_RECEIVED = "18"
    DIAL_HISTORY_FORWARDED = "19"

    def dial(
        self,
        number: str,
        account: str = "Auto",
        mask: str = DIAL_MANUAL,
    ) -> dict:
        """Place a call.  ``account`` is an account id ("1") or "Auto"."""
        query = urllib.parse.urlencode({"type": mask, "acc": account, "num": number})
        # the phone rejects body-less POSTs with 403, so send an empty object
        return self.post(f"/api/contacts/dial?{query}", {})

    def hangup(self) -> dict:
        return self.post("/api/contacts/hangup", {})

    # ------------------------------------------------------------------ system

    def reboot(self) -> dict:
        return self.post("/api/system/reboot", {})
