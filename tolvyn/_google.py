"""TOLVYN Google wrapper — thin configuration layer over google-generativeai."""
from __future__ import annotations

import threading
import warnings

try:
    import google.generativeai as genai
except ImportError as exc:  # pragma: no cover - exercised only when dep is absent
    raise ImportError(
        "Google provider requires google-generativeai: "
        "pip install google-generativeai"
    ) from exc

from tolvyn._config import check_google_endpoint, resolve_tolvyn_key, resolve_fallback_key
from tolvyn._failopen import RedirectRefused

# The endpoint host (without scheme) that points google SDK requests at the proxy.
# Google SDK prepends "https://" and appends the API path, so requests land at:
#   https://proxy.tolvyn.io/v1/proxy/google/v1beta/models/...
# The TOLVYN proxy strips /v1/proxy/google and forwards /v1beta/models/... to Google.
_GOOGLE_DEFAULT_ENDPOINT = "proxy.tolvyn.io/v1/proxy/google"
_GOOGLE_DIRECT_ENDPOINT = "generativelanguage.googleapis.com"

# Track instance count for the multi-instance warning.
_google_instance_count = 0
_google_instance_lock = threading.Lock()


_UPLOAD_REFUSED = (
    "tolvyn.Google: file uploads cannot go through TOLVYN, and the upload would send your TOLVYN key to Google. "
    "Upload with your Google key using a separate client, then pass the file in a request through TOLVYN."
)


def _upload_refused(*_args, **_kwargs):
    raise RuntimeError(_UPLOAD_REFUSED)


def _refuse_uploads() -> None:
    # Every upload path ends in the file client's create_file, which first sends the key in a URL to Google's discovery
    # endpoint; refusing it there also covers a reference to upload_file taken before tolvyn.Google().
    from google.generativeai import client as _genai_client
    _genai_client.FileServiceClient.create_file = _upload_refused


def _refuse_redirect(response, *_args, **_kwargs):
    if response.is_redirect:
        response.close()
        raise RedirectRefused(
            f"TOLVYN: the proxy answered {response.status_code} with a redirect; it was not followed, "
            "so no key was sent there.")


def _guard(client):
    """Puts the redirect refusal on the requests session of one google.generativeai client: a sync client keeps its
    transport at _transport, an async one at _client._transport. A client with neither is refused rather than left
    able to follow a redirect with the TOLVYN key."""
    for transport in (getattr(client, "_transport", None), getattr(getattr(client, "_client", None), "_transport", None)):
        session = getattr(transport, "_session", None)
        if session is not None:
            if _refuse_redirect not in session.hooks["response"]:
                session.hooks["response"].append(_refuse_redirect)
            operations = _operations_client(transport)
            if operations is not None:
                _guard(operations)
            return client
    raise RuntimeError(f"tolvyn.Google: cannot refuse redirects for {type(client).__name__}, so it is not used.")


def _operations_client(transport):
    """A REST transport's long-running-operations client (tuning operations poll through it), built lazily with a
    session of its own; None for a transport without one."""
    try:
        return getattr(transport, "operations_client", None)
    except Exception:  # a transport that cannot build one cannot send through one either
        return None


def _refuse_redirects() -> None:
    """Each REST client google.generativeai builds, and its operations client, gets a session that raises on a redirect
    instead of following it with the TOLVYN key in x-goog-api-key (BE-611). Clients are built lazily, by the client
    manager: its two factories are wrapped once."""
    from google.generativeai import client as _genai_client
    manager = _genai_client._client_manager
    if getattr(manager.make_client, "_tolvyn", False):
        return
    make, operations = manager.make_client, manager.get_default_operations_client

    def make_client(name):
        return _guard(make(name))

    def get_default_operations_client():
        return _guard(operations())

    make_client._tolvyn = True
    manager.make_client = make_client
    manager.get_default_operations_client = get_default_operations_client


class Google:
    """
    TOLVYN Google wrapper. Configures google.generativeai to route through the TOLVYN proxy.

    Note: google-generativeai uses process-wide global state via genai.configure().
    Instantiating multiple Google clients in the same process overwrites each other's
    configuration. Use a single instance per process.

    Usage::

        from tolvyn import Google
        g = Google(tolvyn_api_key="tlv_live_...")
        model = g.GenerativeModel("gemini-3.8-flash")
        response = model.generate_content("Hello")
    """

    def __init__(
        self,
        tolvyn_api_key: str | None = None,
        proxy_endpoint: str | None = None,
        fail_open: bool = True,
        google_api_key: str | None = None,
    ) -> None:
        self._tolvyn_key = resolve_tolvyn_key(tolvyn_api_key)
        self._endpoint = check_google_endpoint(proxy_endpoint or _GOOGLE_DEFAULT_ENDPOINT)
        self._fallback_key = resolve_fallback_key(google_api_key, "GOOGLE_API_KEY")

        # Fail-open for Google is not yet supported. The google-generativeai
        # SDK does not expose its HTTP transport in a way that lets us inject the
        # same kind of httpx-based retry transport used for OpenAI and Anthropic.
        # Warn the caller honestly rather than silently swallowing the option.
        if fail_open:
            warnings.warn(
                "tolvyn.Google: fail-open is not yet supported for Google due to "
                "google-generativeai SDK limitations. Requests will NOT fall back "
                "to generativelanguage.googleapis.com if the TOLVYN proxy is "
                "unreachable. Pass fail_open=False to silence this warning.",
                UserWarning,
                stacklevel=2,
            )
        self._fail_open = False

        # Warn on multiple instances — genai.configure() is global.
        global _google_instance_count
        with _google_instance_lock:
            _google_instance_count += 1
            if _google_instance_count > 1:
                warnings.warn(
                    "Multiple tolvyn.Google instances detected. "
                    "genai.configure() is process-global — each new instance "
                    "overwrites the previous configuration. Use a single Google "
                    "instance per process.",
                    UserWarning,
                    stacklevel=2,
                )

        genai.configure(
            api_key=self._tolvyn_key,
            client_options={"api_endpoint": self._endpoint},
            transport="rest",
        )
        # The Files API upload builds its own client with the configured key in a URL, sent to Google outside TOLVYN.
        # That key is now the TOLVYN key, so the upload is refused (BE-663).
        _refuse_uploads()
        _refuse_redirects()

    def GenerativeModel(self, model_name: str, **kwargs) -> genai.GenerativeModel:
        """Return a GenerativeModel routed through the TOLVYN proxy."""
        return genai.GenerativeModel(model_name, **kwargs)

    def list_models(self, **kwargs):
        return genai.list_models(**kwargs)

    def get_model(self, name: str):
        return genai.get_model(name)
