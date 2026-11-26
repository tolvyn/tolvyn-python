"""TOLVYN Anthropic wrapper — thin drop-in over the official anthropic package."""
from __future__ import annotations

import importlib

import anthropic as _anthropic
import httpx

from tolvyn._config import (
    build_tolvyn_headers,
    resolve_fallback_key,
    resolve_proxy_url,
    resolve_tolvyn_key,
)
from tolvyn._failopen import make_failopen_transport, make_failopen_async_transport, guarded_client, guarded_async_client

_ANTHROPIC_DEFAULT_URL = "https://proxy.tolvyn.io/v1/proxy/anthropic/"
_ANTHROPIC_DIRECT_URL = "https://api.anthropic.com"


def _http_module():
    """The httpx-compatible module the installed anthropic builds clients from.

    anthropic 0.x uses httpx; 1.x and later use httpx2 and reject an httpx
    client with TypeError. Read from anthropic's own default client class rather
    than inferred from a version number, so a future move is followed too.
    """
    for cls in getattr(_anthropic, "DefaultHttpxClient", object).__mro__:
        root = cls.__module__.split(".")[0]
        if cls.__name__ == "Client" and root in ("httpx", "httpx2"):
            return importlib.import_module(root)
    return httpx


_HTTP = _http_module()


class Anthropic(_anthropic.Anthropic):
    """
    Drop-in replacement for anthropic.Anthropic that routes through TOLVYN proxy.

    Usage::

        from tolvyn import Anthropic
        client = Anthropic(tolvyn_api_key="tlv_live_...")
    """

    def __init__(
        self,
        tolvyn_api_key: str | None = None,
        proxy_url: str | None = None,
        team: str | None = None,
        service: str | None = None,
        feature: str | None = None,
        agent: str | None = None,
        user: str | None = None,
        end_customer: str | None = None,
        fail_open: bool = True,
        anthropic_api_key: str | None = None,
        **kwargs,
    ) -> None:
        key = resolve_tolvyn_key(tolvyn_api_key)
        url = resolve_proxy_url(proxy_url, _ANTHROPIC_DEFAULT_URL)
        fallback = resolve_fallback_key(anthropic_api_key, "ANTHROPIC_API_KEY")
        headers = build_tolvyn_headers(team, service, feature, agent, user, end_customer)

        # Every client refuses redirects, fail-open on or off (BE-611); a caller's own http_client is used as given.
        if "http_client" not in kwargs:
            transport = make_failopen_transport(url, _ANTHROPIC_DIRECT_URL, fallback, "Anthropic", http=_HTTP) if fail_open and fallback else None
            kwargs["http_client"] = guarded_client(_HTTP, transport)

        super().__init__(
            api_key=key,
            base_url=url,
            default_headers=headers,
            **kwargs,
        )

        self._tolvyn_fail_open: bool = fail_open
        self._tolvyn_fallback_key: str | None = fallback


class AsyncAnthropic(_anthropic.AsyncAnthropic):
    """Async variant of the TOLVYN Anthropic wrapper."""

    def __init__(
        self,
        tolvyn_api_key: str | None = None,
        proxy_url: str | None = None,
        team: str | None = None,
        service: str | None = None,
        feature: str | None = None,
        agent: str | None = None,
        user: str | None = None,
        end_customer: str | None = None,
        fail_open: bool = True,
        anthropic_api_key: str | None = None,
        **kwargs,
    ) -> None:
        key = resolve_tolvyn_key(tolvyn_api_key)
        url = resolve_proxy_url(proxy_url, _ANTHROPIC_DEFAULT_URL)
        fallback = resolve_fallback_key(anthropic_api_key, "ANTHROPIC_API_KEY")
        headers = build_tolvyn_headers(team, service, feature, agent, user, end_customer)

        # Every client refuses redirects, fail-open on or off (BE-611); a caller's own http_client is used as given.
        if "http_client" not in kwargs:
            transport = make_failopen_async_transport(url, _ANTHROPIC_DIRECT_URL, fallback, "Anthropic", http=_HTTP) if fail_open and fallback else None
            kwargs["http_client"] = guarded_async_client(_HTTP, transport)

        super().__init__(
            api_key=key,
            base_url=url,
            default_headers=headers,
            **kwargs,
        )

        self._tolvyn_fail_open: bool = fail_open
        self._tolvyn_fallback_key: str | None = fallback
