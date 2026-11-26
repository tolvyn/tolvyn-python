"""The SK round's review fixes (26 Nov), over loopback only. 127.0.0.1 is the proxy, localhost another host.
- BE-611: tolvyn.Google's REST session does not follow a redirect from the proxy (the TOLVYN key is x-goog-api-key).
- BE-663: every upload path is refused, including a reference to upload_file taken before tolvyn.Google() and the file
  client's create_file, which sends the key to Google's discovery URL first.
- The guarded clients keep the openai and anthropic packages' own connection limits, fail-open on and off.
- D1: a retry by the provider SDK (x-stainless-retry-count above 0) never goes direct: an earlier attempt may have been
  sent.
"""
import asyncio
import socket
import threading

import googleapiclient.http
import google.generativeai.files as genai_files
import pytest

import tolvyn
from tolvyn._failopen import RedirectRefused
from .test_sk_round import KEY, PK, _refused_in, hosts  # noqa: F401  (the fixture)

EARLY_UPLOAD = genai_files.upload_file  # taken before any tolvyn.Google()


def _google(base):
    return tolvyn.Google(tolvyn_api_key=KEY, proxy_endpoint=f"{base}/v1/proxy/google", fail_open=False)


@pytest.mark.parametrize("code", [302, 307])
@pytest.mark.parametrize("call", ["generate_content", "get_model"])
def test_google_does_not_follow_a_redirect_from_the_proxy(hosts, code, call):  # noqa: F811
    seen, proxies = hosts
    before = seen["other"]
    g = _google(proxies[code])
    with pytest.raises(RedirectRefused):
        if call == "generate_content":
            g.GenerativeModel("gemini-x").generate_content("hi")
        else:
            g.get_model("models/gemini-x")
    assert seen["other"] == before


@pytest.mark.parametrize("code", [302, 307])
@pytest.mark.parametrize("call", ["generate_content_async", "operations"])
def test_google_async_and_operations_do_not_follow_a_redirect(hosts, code, call):  # noqa: F811
    from google.generativeai import client as genai_client
    seen, proxies = hosts
    before = seen["other"]
    g = _google(proxies[code])
    with pytest.raises(Exception) as ei:
        if call == "generate_content_async":
            asyncio.run(g.GenerativeModel("gemini-x").generate_content_async("hi"))
        else:
            genai_client.get_default_operations_client().get_operation("tunedModels/x/operations/y")
    assert _refused_in(ei.value), repr(ei.value)
    assert seen["other"] == before


@pytest.mark.parametrize("code", [302, 307])
def test_a_model_clients_own_operations_client_refuses_a_redirect(hosts, code):  # noqa: F811
    """A tuning operation polls through the model client's own operations client, built lazily by its transport,
    without get_default_operations_client(); it must refuse a redirect too."""
    from google.generativeai import client as genai_client
    seen, proxies = hosts
    before = seen["other"]
    _google(proxies[code])
    operations = genai_client.get_default_model_client()._transport.operations_client
    with pytest.raises(Exception) as ei:
        operations.get_operation("tunedModels/x/operations/y")
    assert _refused_in(ei.value), repr(ei.value)
    assert seen["other"] == before


def test_a_client_whose_session_cannot_be_found_is_refused():
    from tolvyn._google import _guard
    with pytest.raises(RuntimeError, match="cannot refuse redirects"):
        _guard(object())


@pytest.fixture
def nothing_sent(monkeypatch):
    sent = []

    def execute(self, *a, **k):
        sent.append(self.uri)
        raise AssertionError("the upload path sent a request")

    monkeypatch.setattr(googleapiclient.http.HttpRequest, "execute", execute)
    yield sent
    assert sent == []


def test_an_upload_file_taken_before_tolvyn_google_is_refused(nothing_sent):
    tolvyn.Google(tolvyn_api_key=KEY, fail_open=False)
    with pytest.raises(RuntimeError, match="TOLVYN key"):
        EARLY_UPLOAD("/nonexistent-file-for-the-test.txt")


def test_the_file_clients_create_file_is_refused(nothing_sent):
    from google.generativeai import client as genai_client
    tolvyn.Google(tolvyn_api_key=KEY, fail_open=False)
    with pytest.raises(RuntimeError, match="TOLVYN key"):
        genai_client.get_default_file_client().create_file("/nonexistent-file-for-the-test.txt")


POOLS = {
    "OpenAI": lambda fo: tolvyn.OpenAI(tolvyn_api_key=KEY, openai_api_key=PK if fo else None, fail_open=fo),
    "AsyncOpenAI": lambda fo: tolvyn.AsyncOpenAI(tolvyn_api_key=KEY, openai_api_key=PK if fo else None, fail_open=fo),
    "Anthropic": lambda fo: tolvyn.Anthropic(tolvyn_api_key=KEY, anthropic_api_key=PK if fo else None, fail_open=fo),
    "AsyncAnthropic": lambda fo: tolvyn.AsyncAnthropic(tolvyn_api_key=KEY, anthropic_api_key=PK if fo else None, fail_open=fo),
    "DeepSeek": lambda fo: tolvyn.DeepSeek(tolvyn_api_key=KEY, deepseek_api_key=PK if fo else None, fail_open=fo),
}


@pytest.mark.parametrize("name", list(POOLS))
@pytest.mark.parametrize("fo", [True, False])
def test_the_guarded_client_keeps_the_sdks_connection_limits(name, fo):
    client = POOLS[name](fo)._client
    pool = client._transport._pool
    assert (pool._max_connections, pool._max_keepalive_connections) == (1000, 100)
    # Two layers against a redirect: the response hook (the behaviour tests) and redirects off (seen only here).
    assert client.follow_redirects is False


def _sent_then_gone():
    """A proxy that reads one request, stops listening, then drops the connection: the request was sent, and a retry
    finds the port refused."""
    ls = socket.socket()
    ls.bind(("127.0.0.1", 0))
    ls.listen(1)
    seen = []

    def run():
        c, _ = ls.accept()
        seen.append(c.recv(65536))
        ls.close()
        c.close()

    threading.Thread(target=run, daemon=True).start()
    return f"http://127.0.0.1:{ls.getsockname()[1]}", seen


RETRYING = {
    "OpenAI": lambda b: tolvyn.OpenAI(tolvyn_api_key=KEY, openai_api_key=PK, proxy_url=f"{b}/v1/proxy/openai/",
                                      max_retries=1).chat.completions.create(model="m", messages=[{"role": "user", "content": "hi"}]),
    "DeepSeek": lambda b: tolvyn.DeepSeek(tolvyn_api_key=KEY, deepseek_api_key=PK, proxy_url=f"{b}/v1/proxy/deepseek/",
                                          max_retries=1).chat.completions.create(model="m", messages=[{"role": "user", "content": "hi"}]),
    "Anthropic": lambda b: tolvyn.Anthropic(tolvyn_api_key=KEY, anthropic_api_key=PK, proxy_url=f"{b}/v1/proxy/anthropic/",
                                            max_retries=1).messages.create(model="m", max_tokens=1, messages=[{"role": "user", "content": "hi"}]),
    "AsyncOpenAI": lambda b: asyncio.run(tolvyn.AsyncOpenAI(tolvyn_api_key=KEY, openai_api_key=PK, proxy_url=f"{b}/v1/proxy/openai/",
                                                            max_retries=1).chat.completions.create(model="m", messages=[{"role": "user", "content": "hi"}])),
}


@pytest.mark.parametrize("name", list(RETRYING))
def test_an_sdk_retry_after_a_sent_attempt_never_goes_direct(name, capfd):
    base, seen = _sent_then_gone()
    with pytest.raises(Exception):
        RETRYING[name](base)
    assert len(seen) == 1
    assert "routing direct" not in capfd.readouterr().err


@pytest.fixture
def https_marker_proxy(tmp_path, monkeypatch):
    """An https stand-in for TOLVYN answering 503 with X-Tolvyn-Unavailable: 1. Its self-signed certificate, made for
    the test, is trusted through SSL_CERT_FILE (read by httpx when a client is built)."""
    import http.server
    import ssl
    import subprocess
    priv, chain = tmp_path / "tls_k", tmp_path / "tls_c"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
                    "-keyout", str(priv), "-out", str(chain), "-days", "1", "-subj", "/CN=127.0.0.1",
                    "-addext", "subjectAltName=IP:127.0.0.1"], check=True, capture_output=True)
    monkeypatch.setenv("SSL_CERT_FILE", str(chain))
    hits = []

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            self.rfile.read(int(self.headers.get("content-length") or 0))
            hits.append(self.path)
            self.send_response(503)
            self.send_header("X-Tolvyn-Unavailable", "1")
            self.send_header("content-length", "0")
            self.end_headers()

    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(str(chain), str(priv))
    s.socket = ctx.wrap_socket(s.socket, server_side=True)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"https://127.0.0.1:{s.server_address[1]}", hits
    s.shutdown()


def test_the_marker_from_an_https_proxy_still_fails_open(https_marker_proxy, capfd):
    """The https rule (BE-612) does not get in the way of fail-open: TOLVYN's own 503 over https still goes direct."""
    base, hits = https_marker_proxy
    with pytest.raises(Exception):  # the direct request has nowhere to go in the sandbox
        tolvyn.OpenAI(tolvyn_api_key=KEY, openai_api_key=PK, proxy_url=f"{base}/v1/proxy/openai/",
                      max_retries=0).chat.completions.create(model="m", messages=[{"role": "user", "content": "hi"}])
    assert hits == ["/v1/proxy/openai/chat/completions"]
    assert "routing direct" in capfd.readouterr().err


@pytest.fixture(scope="module")
def other_on_127_0_0_2():
    """A stand-in on 127.0.0.2: this machine, but not a name the rule accepts over http."""
    from .test_sk_round import _server
    seen = []

    def answer(h):
        seen.append(h.path)
        h.send_response(200)
        h.send_header("content-type", "application/json")
        h.send_header("content-length", "2")
        h.end_headers()
        h.wfile.write(b"{}")

    s = _server("127.0.0.2", answer)
    yield f"http://127.0.0.2:{s.server_address[1]}", seen
    s.shutdown()


def _with_base(name, fo, base):
    """The client's base_url set after it was built (with_options() does not work on these wrappers: it rebuilds the
    client without the TOLVYN key)."""
    proxy = "http://127.0.0.1:9/v1/proxy/x/"
    msgs = [{"role": "user", "content": "hi"}]
    if name == "OpenAI":
        c = tolvyn.OpenAI(tolvyn_api_key=KEY, openai_api_key=PK if fo else None, fail_open=fo, proxy_url=proxy, max_retries=0)
        c.base_url = base + "/v1/"
        return c.chat.completions.create(model="m", messages=msgs)
    if name == "DeepSeek":
        c = tolvyn.DeepSeek(tolvyn_api_key=KEY, deepseek_api_key=PK if fo else None, fail_open=fo, proxy_url=proxy, max_retries=0)
        c.base_url = base + "/v1/"
        return c.chat.completions.create(model="m", messages=msgs)
    if name == "Anthropic":
        c = tolvyn.Anthropic(tolvyn_api_key=KEY, anthropic_api_key=PK if fo else None, fail_open=fo, proxy_url=proxy, max_retries=0)
        c.base_url = base + "/"
        return c.messages.create(model="m", max_tokens=1, messages=msgs)
    c = tolvyn.AsyncOpenAI(tolvyn_api_key=KEY, openai_api_key=PK if fo else None, fail_open=fo, proxy_url=proxy, max_retries=0)
    c.base_url = base + "/v1/"
    return asyncio.run(c.chat.completions.create(model="m", messages=msgs))


def _says_https(e):
    while e is not None:
        if "must start with https://" in str(e):
            return True
        e = e.__cause__ or e.__context__
    return False


@pytest.mark.parametrize("name", ["OpenAI", "DeepSeek", "Anthropic", "AsyncOpenAI"])
@pytest.mark.parametrize("fo", [True, False])
def test_the_url_rule_holds_for_a_base_url_given_later(other_on_127_0_0_2, name, fo):
    """Decision 2 (Gate 2): every URL a client sends to is held to the rule, a base_url set later included."""
    base, seen = other_on_127_0_0_2
    before = len(seen)
    with pytest.raises(Exception) as ei:
        _with_base(name, fo, base)
    assert _says_https(ei.value), repr(ei.value)
    assert len(seen) == before
