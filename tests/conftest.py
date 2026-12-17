"""Shared pytest configuration for the integration tests."""

from __future__ import annotations

import asyncio

pytest_plugins = "pytest_homeassistant_custom_component"

# pytest-asyncio clears the current event loop after an async test.  The Home
# Assistant plugin's autouse fixtures still call ``asyncio.get_event_loop()``
# for plain sync tests, which raises on the Home Assistant event loop policy in
# Python 3.13.  Fall back to creating a fresh loop like the default policy does.
_policy = asyncio.get_event_loop_policy()
if hasattr(_policy, "get_event_loop") and _policy.__class__.__name__ == (
    "HassEventLoopPolicy"
):
    _original_get_event_loop = _policy.get_event_loop

    def _get_event_loop() -> asyncio.AbstractEventLoop:
        try:
            return _original_get_event_loop()
        except RuntimeError:
            loop = _policy.new_event_loop()
            _policy.set_event_loop(loop)
            return loop

    _policy.get_event_loop = _get_event_loop  # type: ignore[method-assign]
