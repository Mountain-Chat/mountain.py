"""Synchronous, beginner-friendly Mountain bot client."""

from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import quote
from typing import Any

import requests

from dotenv import load_dotenv

from ._urls import DEFAULT_BASE_URL, http_url, normalize_base_url
from .errors import APIError, MountainError
from .gateway import Gateway

load_dotenv()


class Bot:
    """A synchronous client for the Mountain HTTP API and WebSocket gateway.

    The token defaults to MOUNTAIN_BOT_TOKEN from the environment or .env file.
    You can also pass it explicitly: Bot("mtc_...").
    """

    def __init__(
        self,
        token: str | None = None,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 15.0,
    ) -> None:
        load_dotenv(Path.cwd() / ".env")
        self.base_url = normalize_base_url(base_url)
        self._token = token or os.getenv("MOUNTAIN_BOT_TOKEN")
        self.timeout = timeout

    def __repr__(self) -> str:
        return f"Bot(base_url={self.base_url!r}, token={'set' if self._token else 'unset'})"

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json", "User-Agent": "mountain.py/0.4.0"}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        return headers

    def request(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        """Send one synchronous request to /v1/<path> and decode its JSON response."""
        try:
            response = requests.request(
                method,
                http_url(self.base_url, path),
                headers=self._headers(),
                json=body,
                timeout=self.timeout,
                allow_redirects=False,
            )
        except requests.RequestException as error:
            raise MountainError(f"Could not reach Mountain API: {error}") from None
        try:
            payload = response.json()
        except ValueError:
            payload = None
        if 300 <= response.status_code < 400:
            raise MountainError("The API redirected the request; check base_url")
        if response.status_code >= 400:
            detail = payload.get("error", {}) if isinstance(payload, dict) else {}
            raise APIError(
                response.status_code,
                str(detail.get("code", "http_error")),
                str(detail.get("message", response.reason or "Request failed")),
            )
        return payload

    def discover(self) -> dict[str, Any]:
        return self.request("GET", "")

    def health(self) -> bool:
        return self.request("GET", "healthz").get("status") == "ok"

    def me(self) -> dict[str, Any]:
        return self.request("GET", "auth/me")

    def user(self, user_id: str) -> dict[str, Any]:
        """Read this bot's own profile only; bots cannot enumerate human profiles."""
        _validate_id(user_id, "user_id")
        identity = self.me()
        if identity.get("type") == "bot" and user_id != str(identity.get("id")):
            raise ValueError("Bots may only read their own profile")
        return self.request("GET", f"users/{quote(user_id, safe='')}")["user"]

    def bot_profile(self) -> dict[str, Any]:
        """Return this bot's limited identity, owner, and installation counts."""
        identity = self.me()
        if identity.get("type") != "bot":
            raise ValueError("Bot credentials are required")
        return self.request("GET", "bot/profile")["bot"]

    def channels(self) -> list[dict[str, Any]]:
        """List accessible conversations without exposing other members' profiles."""
        channels = self.request("GET", "channels")["channels"]
        identity = self.me()
        if identity.get("type") != "bot":
            return channels
        bot_id = str(identity.get("id", ""))
        sanitized = []
        for channel in channels:
            item = dict(channel)
            if item.get("kind") == "dm":
                item["title"] = "Direct Message"
            members = item.get("members")
            if isinstance(members, list):
                item["members"] = [member for member in members
                                   if isinstance(member, dict) and str(member.get("id")) == bot_id]
            for key in ("peer_id", "peer_status_text", "peer_status_emoji",
                        "peer_presence", "peer_presence_image_key"):
                item.pop(key, None)
            sanitized.append(item)
        return sanitized

    def channel(self, channel_id: str) -> dict[str, Any]:
        _validate_id(channel_id, "channel_id")
        channel = self.request("GET", f"channels/{quote(channel_id, safe='')}")["channel"]
        identity = self.me()
        if identity.get("type") != "bot":
            return channel
        item = dict(channel)
        if item.get("kind") == "dm":
            item["title"] = "Direct Message"
        bot_id = str(identity.get("id", ""))
        members = item.get("members")
        if isinstance(members, list):
            item["members"] = [member for member in members
                               if isinstance(member, dict) and str(member.get("id")) == bot_id]
        for key in ("peer_id", "peer_avatar_key", "peer_status_text", "peer_status_emoji",
                    "peer_presence", "peer_presence_image_key"):
            item.pop(key, None)
        return item

    def messages(self, channel_id: str, *, limit: int = 50) -> list[dict[str, Any]]:
        _validate_id(channel_id, "channel_id")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
            raise ValueError("limit must be an integer from 1 to 100")
        return self.request("GET", f"channels/{quote(channel_id, safe='')}/messages?limit={limit}")["messages"]

    def command_prefix(self, prefix: str | None = None) -> str:
        """Read or update this bot's command prefix (default: '/')."""
        if prefix is None:
            return self.request("GET", "bot")["command_prefix"]
        if not isinstance(prefix, str) or not 1 <= len(prefix) <= 8 or any(ch.isspace() for ch in prefix):
            raise ValueError("prefix must be 1–8 non-whitespace characters")
        return self.request("PATCH", "bot", {"command_prefix": prefix})["command_prefix"]

    def gateway(self) -> Gateway:
        if not self._token:
            raise MountainError("Set MOUNTAIN_BOT_TOKEN or pass a token to Bot()")
        return Gateway(self.base_url, self._token)

def _validate_id(value: str, name: str) -> None:
    if not isinstance(value, str) or not 1 <= len(value) <= 64:
        raise ValueError(f"{name} must contain 1 to 64 characters")


class Client(Bot):
    """Compatibility wrapper for the older URL-first Client constructor.

    New code should use Bot(token). Client also accepts Client(token), while
    existing Client(base_url, token) integrations continue to work.
    """

    def __init__(
        self,
        base_url_or_token: str | None = None,
        token: str | None = None,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 15.0,
    ) -> None:
        if isinstance(base_url_or_token, str) and "://" in base_url_or_token:
            super().__init__(token, base_url=base_url_or_token, timeout=timeout)
        else:
            super().__init__(base_url_or_token or token, base_url=base_url, timeout=timeout)
