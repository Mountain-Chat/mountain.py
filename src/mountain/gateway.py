"""WebSocket gateway client."""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import AsyncIterator
from types import TracebackType
from typing import Any

import aiohttp

from ._urls import gateway_url, normalize_base_url
from .errors import GatewayError

PRESENCE_STATUSES = ("online", "idle", "dnd", "invisible")
MAX_MESSAGE_LENGTH = 4000


class Gateway:
    """One live connection. Use it as an async context manager, then iterate events.

    >>> async with Gateway(base_url, token) as gateway:
    ...     async for event in gateway:
    ...         print(event["op"], event.get("d"))

    Heartbeats are sent automatically using the interval from the ``ready`` event
    (which is also available as ``gateway.ready``). Events are plain dictionaries
    with ``op`` and ``d`` keys; this client does not interpret them beyond that.
    """

    def __init__(self, base_url: str, token: str) -> None:
        if not token:
            raise GatewayError("A token is required to connect to the gateway")
        self.url = gateway_url(normalize_base_url(base_url))
        self._token = token
        self._session: aiohttp.ClientSession | None = None
        self._ws: aiohttp.ClientWebSocketResponse | None = None
        self._beat: asyncio.Task[None] | None = None
        self._sequence = 0
        self.ready: dict[str, Any] | None = None

    def __repr__(self) -> str:
        return f"Gateway(url={self.url!r})"

    async def __aenter__(self) -> Gateway:
        await self.connect()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.close()

    async def connect(self) -> dict[str, Any]:
        """Open the connection and return the ``ready`` payload."""
        self._session = aiohttp.ClientSession()
        try:
            self._ws = await self._session.ws_connect(
                self.url, headers={"Authorization": f"Bearer {self._token}"}, heartbeat=None
            )
        except aiohttp.WSServerHandshakeError as error:
            await self.close()
            raise GatewayError(f"The gateway refused the connection (HTTP {error.status})") from None
        except aiohttp.ClientError as error:
            await self.close()
            raise GatewayError(f"Could not reach the gateway: {error}") from None
        first = await self._receive()
        if first is None or first.get("op") != "ready" or not isinstance(first.get("d"), dict):
            await self.close()
            raise GatewayError("The gateway did not send a ready event")
        self.ready = first["d"]
        interval = self.ready.get("heartbeat_interval", 30000)
        seconds = max(1.0, float(interval) / 1000) if isinstance(interval, (int, float)) else 30.0
        self._beat = asyncio.create_task(self._heartbeat(seconds))
        return self.ready

    async def close(self) -> None:
        if self._beat is not None:
            self._beat.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._beat
            self._beat = None
        if self._ws is not None and not self._ws.closed:
            await self._ws.close()
        if self._session is not None and not self._session.closed:
            await self._session.close()
        self._ws = self._session = None

    async def _heartbeat(self, seconds: float) -> None:
        while True:
            await asyncio.sleep(seconds)
            self._sequence += 1
            await self.send("heartbeat", self._sequence)

    async def _receive(self) -> dict[str, Any] | None:
        assert self._ws is not None
        message = await self._ws.receive()
        if message.type == aiohttp.WSMsgType.TEXT:
            try:
                data = json.loads(message.data)
            except ValueError:
                raise GatewayError("The gateway sent invalid JSON") from None
            if not isinstance(data, dict) or not isinstance(data.get("op"), str):
                raise GatewayError("The gateway sent an unexpected message")
            return data
        return None  # closed, closing or an error: the stream ends

    def __aiter__(self) -> AsyncIterator[dict[str, Any]]:
        return self._events()

    async def _events(self) -> AsyncIterator[dict[str, Any]]:
        while self._ws is not None and not self._ws.closed:
            event = await self._receive()
            if event is None:
                return
            yield event

    async def send(self, op: str, data: Any = None) -> None:
        """Send one raw event."""
        if self._ws is None or self._ws.closed:
            raise GatewayError("The gateway is not connected")
        await self._ws.send_str(json.dumps({"op": op, "d": data}))

    async def send_dm(self, channel_id: str, content: str) -> None:
        """Send a direct message (the server checks that you belong to the channel)."""
        text = content.strip()
        if not 1 <= len(text) <= MAX_MESSAGE_LENGTH:
            raise ValueError(f"A message must be 1 to {MAX_MESSAGE_LENGTH} characters long")
        await self.send("dm_send", {"channel_id": channel_id, "content": text})

    async def typing_start(self, channel_id: str) -> None:
        await self.send("typing_start", {"channel_id": channel_id})

    async def typing_stop(self, channel_id: str) -> None:
        await self.send("typing_stop", {"channel_id": channel_id})

    async def set_presence(self, status: str) -> None:
        """Set your status: ``online``, ``idle``, ``dnd`` or ``invisible``."""
        if status not in PRESENCE_STATUSES:
            raise ValueError(f"status must be one of {', '.join(PRESENCE_STATUSES)}")
        await self.send("presence_update", {"status": status})
