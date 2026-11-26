# tolvyn

Drop-in replacement for `openai`, `anthropic`, Google's `google-generativeai` and DeepSeek. One line change. Every AI call metered, attributed, and governed.

[![PyPI version](https://img.shields.io/pypi/v/tolvyn.svg)](https://pypi.org/project/tolvyn/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**10,000 free requests a month. No credit card.**

## Install

```bash
pip install tolvyn
```

Python 3.9 or later required.

For Google support:

```bash
pip install "tolvyn[google]"
```

## Quick start

```python
# Before
from openai import OpenAI
client = OpenAI()

# After — one line change
from tolvyn import OpenAI
client = OpenAI(
    tolvyn_api_key="tlv_live_...",
    team="backend",
    service="summariser",
)

# Everything else stays the same
response = client.chat.completions.create(
    model="gpt-6-luna",
    messages=[{"role": "user", "content": "Hello"}],
)
```

## All four providers

```python
from tolvyn import OpenAI, Anthropic, Google, DeepSeek

# OpenAI
oai = OpenAI(
    tolvyn_api_key="tlv_live_...",
    openai_api_key="sk-...",            # optional — enables fail-open fallback
)

# Anthropic
anth = Anthropic(
    tolvyn_api_key="tlv_live_...",
    anthropic_api_key="sk-ant-...",     # optional — enables fail-open fallback
)

# Google (requires the [google] extra)
goog = Google(tolvyn_api_key="tlv_live_...")
model = goog.GenerativeModel("gemini-3.8-flash")

# DeepSeek (OpenAI-compatible; used exactly like OpenAI)
ds = DeepSeek(
    tolvyn_api_key="tlv_live_...",
    deepseek_api_key="sk-...",          # optional — enables fail-open fallback
)
```

## Async

`AsyncOpenAI` and `AsyncAnthropic` mirror the sync classes:

```python
import asyncio
from tolvyn import AsyncOpenAI, AsyncAnthropic

async def main():
    openai_client = AsyncOpenAI(tolvyn_api_key="tlv_live_...")
    anth_client = AsyncAnthropic(tolvyn_api_key="tlv_live_...")

    openai_resp, anth_resp = await asyncio.gather(
        openai_client.chat.completions.create(
            model="gpt-6-luna",
            messages=[{"role": "user", "content": "Hello"}],
        ),
        anth_client.messages.create(
            model="claude-haiku-4-5",
            max_tokens=1024,
            messages=[{"role": "user", "content": "Hello"}],
        ),
    )

asyncio.run(main())
```

There is no `AsyncGoogle` class — Google's SDK uses process-global configuration, so async calls go through the same `Google` instance via `generate_content_async`.

## Attribution headers

Set any combination of these on construction; the SDK sends them as `X-Tolvyn-*` headers automatically:

```python
client = OpenAI(
    tolvyn_api_key="tlv_live_...",
    team="backend",
    service="invoice-summarizer",
    feature="summarize",
    agent="claude-code",
    user="alice@company.com",
    end_customer="acme-corp",
)
```

The TOLVYN proxy strips all six headers before forwarding the request upstream — they never reach OpenAI/Anthropic/Google.

## Fail-open behavior

If TOLVYN's proxy is unreachable, the SDK automatically retries the request directly against the provider (requires `openai_api_key` / `anthropic_api_key` to be set). Disable with `fail_open=False`.

Triggers only when the request never reached TOLVYN — `httpx.ConnectError` (refused,
DNS failure, TLS handshake) or `httpx.ConnectTimeout` — or on an HTTP 503 carrying
`X-Tolvyn-Unavailable: 1`.

Fail-open does NOT trigger on: 4xx errors (auth failures, budget and rate limits, kill
switch, bad requests), a plain 503 (the provider's own, passed through), or a timeout
or reset after the request was sent — TOLVYN may already have forwarded it, and a
direct retry would be a second, unmetered provider call. A retry made by the openai or anthropic package itself
(`max_retries`) does not go direct either, since an earlier attempt may have been sent; this relies on the package
numbering its retries (the `x-stainless-retry-count` header), which openai does from 1.47.0, the version this package
requires, and current anthropic versions do.

The direct request never carries `X-Tolvyn-*` headers, whether set on the client or
per request.

Requests that fail open bypass the proxy and are not metered for that call.

The SDK does not follow redirects from the proxy URL: a redirect is returned as an error, so your keys are not sent
to another address. This holds for `tolvyn.Google` too. Every URL a client sends to follows the proxy URL rule, a
`base_url` set after the client was built included. If you pass your own `http_client`, it is used as given, so these
checks are yours to make: set `follow_redirects=False` on it.

### Google limitations

The `Google` class accepts `fail_open` for API parity but **fail-open is not yet supported for Google** due to an upstream `google-generativeai` SDK limitation (no httpx transport hook). The SDK emits a `UserWarning` when `fail_open=True` is passed to `Google` so callers know it won't trigger. Pass `fail_open=False` to silence.

`google-generativeai` also uses process-global configuration via `genai.configure()`. Creating a second `Google` instance in the same process overwrites the first's config — the SDK emits a `UserWarning` in that case. Use one `Google` per process.

`genai.upload_file()` is not available through `tolvyn.Google`: it raises an error, because the upload would send your
TOLVYN key to Google outside TOLVYN. Upload the file with your own Google key, then pass it in a request through
TOLVYN.

## Environment variables

| Variable | Required | Description |
|---|---|---|
| `TOLVYN_API_KEY` | Yes (unless `tolvyn_api_key` is passed) | Your TOLVYN API key (`tlv_live_...`) |
| `OPENAI_API_KEY` | For fail-open | Fallback OpenAI key |
| `ANTHROPIC_API_KEY` | For fail-open | Fallback Anthropic key |
| `GOOGLE_API_KEY` | Reserved | Accepted but currently unused (see Google limitations) |
| `TOLVYN_PROXY_URL` | No | Override the proxy URL. It must start with `https://`; `http://` is accepted only for `localhost`, `127.0.0.1` and `[::1]`. A host other than `proxy.tolvyn.io` prints a one-time warning, because your TOLVYN key and your prompts are sent to it. |

```bash
export TOLVYN_API_KEY="tlv_live_..."
export OPENAI_API_KEY="sk-..."
```

```python
from tolvyn import OpenAI
client = OpenAI()   # picks up TOLVYN_API_KEY automatically
```

## API keys

- Production keys start with `tlv_live_`
- Test keys start with `tlv_test_` (use these in CI / staging)
- Get your key at [app.tolvyn.io](https://app.tolvyn.io) → API Keys
- **Provider keys** (OpenAI / Anthropic / Google) go in the dashboard under **Account → Provider Keys** — never in code. They are stored encrypted server-side.

## Changelog

[github.com/tolvyn/tolvyn-cli/releases](https://github.com/tolvyn/tolvyn-cli/releases)

## Links

- Docs: [docs.tolvyn.io/sdks/python](https://docs.tolvyn.io/sdks/python)
- Quickstart: [docs.tolvyn.io/getting-started/quickstart](https://docs.tolvyn.io/getting-started/quickstart)
- Dashboard: [app.tolvyn.io](https://app.tolvyn.io)
- Issues: [github.com/tolvyn/tolvyn-python/issues](https://github.com/tolvyn/tolvyn-python/issues)

## Feedback

[founder@tolvyn.io](mailto:founder@tolvyn.io) — we read every message.

---

© 2026 TOLVYN. MIT licensed.
