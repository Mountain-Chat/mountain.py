"""HTTP client for the Mountain API."""

from __future__ import annotations

from types import TracebackType
from typing import Any
from urllib.parse import quote

import aiohttp

from ._urls import http_url, normalize_base_url
from .errors import APIError, MountainError
from .gateway import Gateway


class Client:
    """Talks to the Mountain HTTP API with a bearer token.

    >>> async with Client("https://api.example.com", token) as client:
    ...     me = await client.me()
    """

    def __init__(self, base_url: str, token: str | None = None, *, timeout: float = 15.0) -> None:
        self.base_url = normalize_base_url(base_url)
        self._token = token
        self._timeout = aiohttp.ClientTimeout(total=timeout)
        self._session: aiohttp.ClientSession | None = None

    def __repr__(self) -> str:  # never show the token
        return f"Client(base_url={self.base_url!r}, token={'set' if self._token else 'unset'})"

    async def __aenter__(self) -> Client:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.close()

    async def close(self) -> None:
        if self._session is not None and not self._session.closed:
            await self._session.close()
        self._session = None

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json", "User-Agent": "mountain.py"}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        return headers

    async def request(self, method: str, path: str) -> Any:
        """Send one request to ``/v1/<path>`` and return the decoded JSON body."""
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(timeout=self._timeout)
        async with self._session.request(
            method, http_url(self.base_url, path), headers=self._headers(), allow_redirects=False
        ) as response:
            try:
                body = await response.json(content_type=None)
            except (ValueError, aiohttp.ContentTypeError):
                body = None
            if response.status >= 400:
                error = body.get("error", {}) if isinstance(body, dict) else {}
                raise APIError(
                    response.status,
                    str(error.get("code", "http_error")),
                    str(error.get("message", response.reason or "Request failed")),
                )
            if 300 <= response.status < 400:
                raise MountainError("The API redirected the request; check base_url")
            return body

    async def discover(self) -> dict[str, Any]:
        """``GET /v1``: API name, version, gateway path and configuration status."""
        return await self.request("GET", "")

    async def health(self) -> bool:
        """``GET /v1/healthz``: true when the API reports ``ok``."""
        body = await self.request("GET", "healthz")
        return isinstance(body, dict) and body.get("status") == "ok"

    async def me(self) -> dict[str, Any]:
        """``GET /v1/auth/me``: the id, type (``user`` or ``bot``) and scopes of the token."""
        return await self.request("GET", "auth/me")

    async def user(self, user_id: str) -> dict[str, Any]:
        """Read a public profile with ``users:read``; private account fields are omitted."""
        if not user_id or len(user_id) > 64:
            raise ValueError("user_id must contain 1 to 64 characters")
        body = await self.request("GET", f"users/{quote(user_id, safe='')}")
        return body["user"]

    async def channels(self) -> list[dict[str, Any]]:
        """List conversations the token's account belongs to (``channels:read``)."""
        body = await self.request("GET", "channels")
        return body["channels"]

    async def channel(self, channel_id: str) -> dict[str, Any]:
        """Read one conversation after the server verifies membership (``channels:read``)."""
        if not channel_id or len(channel_id) > 64:
            raise ValueError("channel_id must contain 1 to 64 characters")
        body = await self.request("GET", f"channels/{quote(channel_id, safe='')}")
        return body["channel"]

    async def messages(self, channel_id: str, *, limit: int = 50) -> list[dict[str, Any]]:
        """Read the latest 1–100 messages in a conversation (``messages:read``)."""
        if not channel_id or len(channel_id) > 64:
            raise ValueError("channel_id must contain 1 to 64 characters")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
            raise ValueError("limit must be an integer from 1 to 100")
        body = await self.request("GET", f"channels/{quote(channel_id, safe='')}/messages?limit={limit}")
        return body["messages"]

    def gateway(self) -> Gateway:
        """A gateway connection that uses this client's address and token."""
        if not self._token:
            raise MountainError("A token is required to connect to the gateway")
        return Gateway(self.base_url, self._token)
