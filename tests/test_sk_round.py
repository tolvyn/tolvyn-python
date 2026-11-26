"""The SK round's tests for the Python SDK, over loopback only (run in a no-network sandbox). 127.0.0.1 is the proxy,
localhost another host.
- BE-612: a proxy URL that is not https is refused, except to localhost, 127.0.0.1 and [::1]; by argument and by
  TOLVYN_PROXY_URL; tolvyn.Google's proxy_endpoint too (no scheme means https).
- BE-660: a proxy host other than proxy.tolvyn.io warns once, naming it.
- BE-611: a 302 or 307 from the proxy to another host gives that host nothing, for every wrapper, sync and async,
  fail-open on and off.
- BE-663: after tolvyn.Google(), genai.upload_file() raises a clear error and sends nothing.
"""
import asyncio
import http.server
import threading
import warnings

import pytest

import tolvyn

KEY, PK = "tlv_dummy_key", "provider-dummy-key"
MSGS = [{"role": "user", "content": "hi"}]


def _server(host, handler_fn):
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _go(self):
            n = int(self.headers.get("content-length") or 0)
            if n:
                self.rfile.read(n)
            handler_fn(self)

        do_GET = do_POST = _go

    s = http.server.ThreadingHTTPServer((host, 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


@pytest.fixture(scope="module")
def hosts():
    seen = {"other": 0, "proxy": 0}

    def other(h):
        seen["other"] += 1
        body = b'{"id":"x","object":"chat.completion","created":0,"model":"m","choices":[]}'
        h.send_response(200)
        h.send_header("content-type", "application/json")
        h.send_header("content-length", str(len(body)))
        h.end_headers()
        h.wfile.write(body)

    o = _server("127.0.0.1", other)
    other_base = f"http://localhost:{o.server_address[1]}"
    proxies = {}
    for code in (302, 307):
        def redirect(h, code=code):
            seen["proxy"] += 1
            h.send_response(code)
            h.send_header("location", other_base + h.path)
            h.send_header("content-length", "0")
            h.end_headers()
        proxies[code] = f"http://127.0.0.1:{_server('127.0.0.1', redirect).server_address[1]}"
    yield seen, proxies


def _sync_calls():
    return {
        "OpenAI": lambda b, fo: tolvyn.OpenAI(tolvyn_api_key=KEY, openai_api_key=PK if fo else None, fail_open=fo,
                                              proxy_url=f"{b}/v1/proxy/openai/", max_retries=0
                                              ).chat.completions.create(model="m", messages=MSGS),
        "DeepSeek": lambda b, fo: tolvyn.DeepSeek(tolvyn_api_key=KEY, deepseek_api_key=PK if fo else None, fail_open=fo,
                                                  proxy_url=f"{b}/v1/proxy/deepseek/", max_retries=0
                                                  ).chat.completions.create(model="m", messages=MSGS),
        "Anthropic": lambda b, fo: tolvyn.Anthropic(tolvyn_api_key=KEY, anthropic_api_key=PK if fo else None, fail_open=fo,
                                                    proxy_url=f"{b}/v1/proxy/anthropic/", max_retries=0
                                                    ).messages.create(model="m", max_tokens=1, messages=MSGS),
    }


def _async_calls():
    return {
        "AsyncOpenAI": lambda b, fo: tolvyn.AsyncOpenAI(tolvyn_api_key=KEY, openai_api_key=PK if fo else None, fail_open=fo,
                                                        proxy_url=f"{b}/v1/proxy/openai/", max_retries=0
                                                        ).chat.completions.create(model="m", messages=MSGS),
        "AsyncAnthropic": lambda b, fo: tolvyn.AsyncAnthropic(tolvyn_api_key=KEY, anthropic_api_key=PK if fo else None,
                                                              fail_open=fo, proxy_url=f"{b}/v1/proxy/anthropic/", max_retries=0
                                                              ).messages.create(model="m", max_tokens=1, messages=MSGS),
    }


def _refused_in(e):
    """The refusal itself, not just any error: a 3xx with redirects off raises a status error too."""
    from tolvyn._failopen import RedirectRefused
    while e is not None:
        if isinstance(e, RedirectRefused):
            return True
        e = e.__cause__ or e.__context__
    return False


@pytest.mark.parametrize("name", list(_sync_calls()))
@pytest.mark.parametrize("code", [302, 307])
@pytest.mark.parametrize("fo", [True, False])
def test_a_redirect_from_the_proxy_gives_the_other_host_nothing(hosts, name, code, fo):
    seen, proxies = hosts
    before = seen["other"]
    with pytest.raises(Exception) as ei:
        _sync_calls()[name](proxies[code], fo)
    assert _refused_in(ei.value)
    assert seen["other"] == before


@pytest.mark.parametrize("name", list(_async_calls()))
@pytest.mark.parametrize("code", [302, 307])
@pytest.mark.parametrize("fo", [True, False])
def test_a_redirect_from_the_proxy_gives_the_other_host_nothing_async(hosts, name, code, fo):
    seen, proxies = hosts
    before = seen["other"]
    with pytest.raises(Exception) as ei:
        asyncio.run(_async_calls()[name](proxies[code], fo))
    assert _refused_in(ei.value)
    assert seen["other"] == before


CTORS = {
    "OpenAI": lambda u: tolvyn.OpenAI(tolvyn_api_key=KEY, proxy_url=u),
    "AsyncOpenAI": lambda u: tolvyn.AsyncOpenAI(tolvyn_api_key=KEY, proxy_url=u),
    "Anthropic": lambda u: tolvyn.Anthropic(tolvyn_api_key=KEY, proxy_url=u),
    "AsyncAnthropic": lambda u: tolvyn.AsyncAnthropic(tolvyn_api_key=KEY, proxy_url=u),
    "DeepSeek": lambda u: tolvyn.DeepSeek(tolvyn_api_key=KEY, proxy_url=u),
}


@pytest.mark.parametrize("name", list(CTORS))
@pytest.mark.parametrize("url", ["http://example.com/v1/proxy/x/", "http://proxy.tolvyn.io/v1/proxy/x/", "ftp://127.0.0.1/x"])
def test_a_proxy_url_that_is_not_https_is_refused(name, url):
    with pytest.raises(ValueError, match="https://"):
        CTORS[name](url)


@pytest.mark.parametrize("name", list(CTORS))
def test_the_rule_holds_for_tolvyn_proxy_url(name, monkeypatch):
    monkeypatch.setenv("TOLVYN_PROXY_URL", "http://203.0.113.9/v1/proxy/x/")
    with pytest.raises(ValueError, match="https://"):
        CTORS[name](None)


@pytest.mark.parametrize("name", list(CTORS))
@pytest.mark.parametrize("url", ["http://localhost:1/v1/proxy/x/", "http://127.0.0.1:1/v1/proxy/x/", "http://[::1]:1/v1/proxy/x/",
                                 "https://gw.example.com/v1/proxy/x/"])
def test_https_and_this_machine_are_accepted(name, url):
    CTORS[name](url)


def test_the_refusal_shows_no_user_info_or_query():
    with pytest.raises(ValueError) as e:
        tolvyn.OpenAI(tolvyn_api_key=KEY, proxy_url="http://user:secret@example.com/p?key=secret")
    assert "example.com" in str(e.value) and "secret" not in str(e.value)


def test_googles_endpoint_is_held_to_the_rule():
    with pytest.raises(ValueError, match="https://"):
        tolvyn.Google(tolvyn_api_key=KEY, proxy_endpoint="http://example.com/v1/proxy/google", fail_open=False)
    tolvyn.Google(tolvyn_api_key=KEY, proxy_endpoint="http://localhost:1/v1/proxy/google", fail_open=False)
    tolvyn.Google(tolvyn_api_key=KEY, fail_open=False)  # the default: no scheme, so https


def _host_warnings(record, host):
    return [w for w in record if host in str(w.message) and "not proxy.tolvyn.io" in str(w.message)]


def test_a_host_other_than_tolvyns_warns_once_naming_it():
    with warnings.catch_warnings(record=True) as rec:
        warnings.simplefilter("always")
        tolvyn.OpenAI(tolvyn_api_key=KEY, proxy_url="https://gw-once.example.com/v1/proxy/openai/")
        tolvyn.Anthropic(tolvyn_api_key=KEY, proxy_url="https://gw-once.example.com/v1/proxy/anthropic/")
        tolvyn.OpenAI(tolvyn_api_key=KEY)  # the default host
    assert len(_host_warnings(rec, "gw-once.example.com")) == 1
    assert not [w for w in rec if "proxy.tolvyn.io, not" in str(w.message)]


def test_upload_file_through_tolvyn_google_is_refused():
    import google.generativeai as genai
    import google.generativeai.files as genai_files  # the package does not keep `files` as an attribute
    tolvyn.Google(tolvyn_api_key=KEY, fail_open=False)
    with pytest.raises(RuntimeError, match="TOLVYN key"):
        genai.upload_file("/nonexistent-file-for-the-test.txt")
    with pytest.raises(RuntimeError, match="TOLVYN key"):
        genai_files.upload_file("/nonexistent-file-for-the-test.txt")
