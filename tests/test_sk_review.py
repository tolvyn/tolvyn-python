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
from .test_sk_round import KEY, PK, hosts  # noqa: F401  (the fixture)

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
