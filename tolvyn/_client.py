"""TOLVYN OpenAI wrapper — thin drop-in over the official openai package."""
from __future__ import annotations

import openai as _openai
import httpx

from tolvyn._config import (
    build_tolvyn_headers,
    resolve_fallback_key,
    resolve_proxy_url,
    resolve_tolvyn_key,
)
from tolvyn._failopen import make_failopen_transport, make_failopen_async_transport, guarded_client, guarded_async_client

_OPENAI_DEFAULT_URL = "https://proxy.tolvyn.io/v1/proxy/openai/"
_OPENAI_DIRECT_URL = "https://api.openai.com/v1"


class OpenAI(_openai.OpenAI):
    """
    Drop-in replacement for openai.OpenAI that routes through TOLVYN proxy.

    Usage::

        from tolvyn import OpenAI
        client = OpenAI(tolvyn_api_key="tlv_live_...")
        # Everything else identical to openai.OpenAI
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
        openai_api_key: str | None = None,
        **kwargs,
    ) -> None:
        key = resolve_tolvyn_key(tolvyn_api_key)
        url = resolve_proxy_url(proxy_url, _OPENAI_DEFAULT_URL)
        fallback = resolve_fallback_key(openai_api_key, "OPENAI_API_KEY")
        headers = build_tolvyn_headers(team, service, feature, agent, user, end_customer)

        # Build custom httpx client with fail-open transport if requested.
        # Every client refuses redirects, fail-open on or off (BE-611); a caller's own http_client is used as given.
        if "http_client" not in kwargs:
            transport = make_failopen_transport(url, _OPENAI_DIRECT_URL, fallback, "OpenAI") if fail_open and fallback else None
            kwargs["http_client"] = guarded_client(httpx, transport)

        super().__init__(
            api_key=key,
            base_url=url,
            default_headers=headers,
            **kwargs,
        )

        self._tolvyn_fail_open: bool = fail_open
        self._tolvyn_fallback_key: str | None = fallback


class AsyncOpenAI(_openai.AsyncOpenAI):
    """Async variant of the TOLVYN OpenAI wrapper."""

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
        openai_api_key: str | None = None,
        **kwargs,
    ) -> None:
        key = resolve_tolvyn_key(tolvyn_api_key)
        url = resolve_proxy_url(proxy_url, _OPENAI_DEFAULT_URL)
        fallback = resolve_fallback_key(openai_api_key, "OPENAI_API_KEY")
        headers = build_tolvyn_headers(team, service, feature, agent, user, end_customer)

        # Every client refuses redirects, fail-open on or off (BE-611); a caller's own http_client is used as given.
        if "http_client" not in kwargs:
            transport = make_failopen_async_transport(url, _OPENAI_DIRECT_URL, fallback, "OpenAI") if fail_open and fallback else None
            kwargs["http_client"] = guarded_async_client(httpx, transport)

        super().__init__(
            api_key=key,
            base_url=url,
            default_headers=headers,
            **kwargs,
        )

        self._tolvyn_fail_open: bool = fail_open
        self._tolvyn_fallback_key: str | None = fallback
