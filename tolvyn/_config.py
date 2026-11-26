"""Configuration helpers — reads env vars and ~/.tolvyn/config.json."""
import os
import warnings
from urllib.parse import urlsplit, urlunsplit

_DEFAULT_HOST = "proxy.tolvyn.io"
_LOOPBACK = {"localhost", "127.0.0.1", "::1"}
_warned: set = set()


def _shown(raw: str) -> str:
    """The URL as an error may show it: no user info, no query, no fragment."""
    try:
        p = urlsplit(raw)
        host = p.hostname or ""
        if ":" in host:
            host = f"[{host}]"
        if p.port:
            host += f":{p.port}"
        return urlunsplit((p.scheme, host, p.path, "", ""))
    except ValueError:
        return "(not a URL)"


def check_proxy_url(raw: str) -> str:
    """Refuse a proxy URL that is not https, except http to this machine (localhost, 127.0.0.1, [::1]): anywhere else
    the TOLVYN key and the prompts would cross the network readable, and whoever is on the path could forge TOLVYN's
    outage answer and send calls around TOLVYN. A host other than TOLVYN's is used, with one warning per host."""
    try:
        p = urlsplit(raw)
        host = p.hostname
    except ValueError:
        host = None
    if not host:
        raise ValueError(f"TOLVYN: the proxy URL is not a valid URL: {_shown(raw)}")
    if p.scheme != "https" and not (p.scheme == "http" and host in _LOOPBACK):
        raise ValueError(
            "TOLVYN: the proxy URL must start with https:// (http:// is accepted only for localhost): " + _shown(raw))
    if host != _DEFAULT_HOST and host not in _warned:
        _warned.add(host)
        warnings.warn(
            f"TOLVYN: the proxy URL points at {host}, not {_DEFAULT_HOST}. Your TOLVYN key and your prompts are sent "
            f"to {host}.", UserWarning, stacklevel=4)
    return raw


def check_google_endpoint(endpoint: str) -> str:
    """tolvyn.Google's proxy_endpoint: no scheme means https (google-api-core's default); with one, the same rule."""
    check_proxy_url(endpoint if "://" in endpoint else "https://" + endpoint)
    return endpoint


def resolve_tolvyn_key(explicit: str | None) -> str:
    """Return the TOLVYN API key, raising ValueError if none found."""
    if explicit:
        return explicit
    env = os.environ.get("TOLVYN_API_KEY")
    if env:
        return env
    raise ValueError(
        "tolvyn_api_key required. "
        "Pass tolvyn_api_key= or set the TOLVYN_API_KEY environment variable."
    )


def resolve_proxy_url(explicit: str | None, default: str) -> str:
    return check_proxy_url(explicit or os.environ.get("TOLVYN_PROXY_URL", default))


def resolve_fallback_key(explicit: str | None, env_var: str) -> str | None:
    if explicit:
        return explicit
    return os.environ.get(env_var)


def build_tolvyn_headers(
    team: str | None,
    service: str | None,
    feature: str | None,
    agent: str | None,
    user: str | None,
    end_customer: str | None,
) -> dict[str, str]:
    """Return the X-Tolvyn-* attribution headers for non-empty fields."""
    headers: dict[str, str] = {}
    if team:
        headers["X-Tolvyn-Team"] = team
    if service:
        headers["X-Tolvyn-Service"] = service
    if feature:
        headers["X-Tolvyn-Feature"] = feature
    if agent:
        headers["X-Tolvyn-Agent"] = agent
    if user:
        headers["X-Tolvyn-User"] = user
    if end_customer:
        headers["X-Tolvyn-End-Customer"] = end_customer
    return headers
