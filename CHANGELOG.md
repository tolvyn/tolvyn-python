# Changelog

## 0.1.14 — 2026-11-27

### Security

- **A proxy URL must start with `https://`** (`http://` only for `localhost`, `127.0.0.1` and `[::1]`), and a proxy host
  other than `proxy.tolvyn.io` prints a one-time warning naming it. `tolvyn.Google`'s `proxy_endpoint` follows the same
  rule, and so does every URL a client sends to, a `base_url` set after the client was built included.
- **Redirects from the proxy are no longer followed**, with fail-open on or off and for `tolvyn.Google`: a redirect is
  an error, so no key is sent to another address. An `http_client` you pass is used as given.
- **The connection pool keeps the provider SDKs' own limits** (1000 connections), fail-open on or off.
- **A retry made by the openai or anthropic package itself (`max_retries`) no longer goes direct**: an earlier attempt
  may have been sent.
- **`tolvyn.Google` refuses file uploads** (`genai.upload_file()` and the file client), which would send the TOLVYN key
  to Google outside TOLVYN.

### Dependencies

- **openai 1.47.0 or later** (was 1.0.0): 1.47.0 is the first 1.x that numbers its retries in `x-stainless-retry-count`
  (openai-python's changelog, 1.47.0 of 2024-09-20: "send retry count header", 21b0c00). Fail-open needs that number to
  tell a first attempt from a retry.

### Documentation

- README: providers and wording updated (13 Nov). That change was numbered 0.1.14 but never published; it ships here.

## 0.1.13 — 2026-11-04

This release also includes the 0.1.12 changes below.

### Documentation

- **The OpenAI examples in the README now use `gpt-6-luna`.** OpenAI shuts down the
  `gpt-4o` snapshots on 14 January 2027 and recommends `gpt-6-luna` as the replacement.
- **The Google example now uses `gemini-3.8-flash`.** The README and the
  `tolvyn.Google` docstring named `gemini-1.5-flash`, which Google no longer serves.
- **The `tolvyn.DeepSeek` docstring now uses `deepseek-flash`**, DeepSeek's current
  model name. `deepseek-chat` and `deepseek-reasoner` still work.

## 0.1.12 — never published; included in 0.1.13

### Anthropic

- **`tolvyn.Anthropic` and `tolvyn.AsyncAnthropic` now work with `anthropic` 1.x and
  later.** Those releases use `httpx2` instead of `httpx`; the fail-open client is
  now built from whichever of the two the installed `anthropic` uses, so a client
  with a fallback key no longer fails at construction.
- **The `anthropic<1` limit added in 0.1.11 is removed.** Any `anthropic` from 0.20
  up is supported. Tested on 0.125.0, 1.17.0 and 2.3.0, including fail-open.

## 0.1.11 — 2026-10-26

### Fail-open: changed behaviour

- **Fail-open now fires only when TOLVYN is unreachable**: the connection was
  refused, DNS failed, the TLS handshake failed, or connecting timed out
  (`httpx.ConnectError`, `httpx.ConnectTimeout`), or TOLVYN answered 503 with
  `X-Tolvyn-Unavailable: 1`.
- **It no longer fires on a provider's 503.** A plain 503 through the proxy is the
  provider's own and is returned to you; retrying it direct only moved the call out
  of TOLVYN's metering.
- **It no longer fires on read/write timeouts, resets or protocol errors.** Those
  can happen after TOLVYN forwarded the request, and the direct retry was a second,
  unmetered provider call.
- Enforcement responses (kill switch 451, budget/quota 429) never fail open.

### Fail-open: fixes

- The direct request no longer carries any `X-Tolvyn-*` header, set on the client
  or per request (`X-Tolvyn-User` and `X-Tolvyn-End-Customer` can be personal data).
  Reported by Maram Sai Harsha Vardhan Reddy.
- The direct request now sends the provider's Host, not the proxy's.
- The discarded 503 response is closed before the retry.

### Dependencies

- `anthropic` is pinned below 1.0. anthropic 1.x moved to `httpx2`, and
  `tolvyn.Anthropic` / `AsyncAnthropic` raised `TypeError` at construction
  whenever a fallback key was set.
