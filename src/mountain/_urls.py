"""Mountain API and gateway URL helpers."""

from urllib.parse import urlsplit, urlunsplit

from .errors import MountainError

DEFAULT_BASE_URL = "https://mountain.rustdactyl.tech"


def normalize_base_url(base_url: str = DEFAULT_BASE_URL) -> str:
    parts = urlsplit(str(base_url).strip())
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise MountainError("base_url must be an http:// or https:// address")
    if parts.query or parts.fragment or parts.username or parts.password:
        raise MountainError("base_url must not contain credentials, a query or a fragment")
    path = parts.path.rstrip("/")
    if parts.hostname == "mountain.rustdactyl.tech" and not path:
        path = "/api"
    return urlunsplit((parts.scheme, parts.netloc, path, "", ""))


def http_url(base_url: str, path: str) -> str:
    tail = path.strip("/")
    return f"{base_url}/v1" + (f"/{tail}" if tail else "")


def gateway_url(base_url: str) -> str:
    parts = urlsplit(base_url)
    scheme = "wss" if parts.scheme == "https" else "ws"
    return urlunsplit((scheme, parts.netloc, f"{parts.path}/v1/gateway", "", ""))
