"""Address helpers. Mountain serves its API either at ``https://api.<domain>/v1``
or at ``https://<domain>/api/v1``; pass whichever root you use."""

from __future__ import annotations

from urllib.parse import urlsplit, urlunsplit

from .errors import MountainError

API_VERSION = "v1"


def normalize_base_url(base_url: str) -> str:
    """Return ``base_url`` without a trailing slash, after checking it is http(s)."""
    parts = urlsplit(base_url.strip())
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise MountainError("base_url must be an http:// or https:// address")
    if parts.query or parts.fragment or parts.username or parts.password:
        raise MountainError("base_url must not contain credentials, a query or a fragment")
    return urlunsplit((parts.scheme, parts.netloc, parts.path.rstrip("/"), "", ""))


def http_url(base_url: str, path: str) -> str:
    tail = path.strip("/")
    return f"{base_url}/{API_VERSION}" + (f"/{tail}" if tail else "")


def gateway_url(base_url: str) -> str:
    """The WebSocket address for ``base_url`` (``https`` becomes ``wss``)."""
    parts = urlsplit(base_url)
    scheme = "wss" if parts.scheme == "https" else "ws"
    return urlunsplit((scheme, parts.netloc, f"{parts.path}/{API_VERSION}/gateway", "", ""))
