"""Synchronous WebSocket gateway client."""

from __future__ import annotations

import json
import threading
from typing import Any, Iterator

import websocket

from ._urls import gateway_url, normalize_base_url
from .errors import GatewayError

PRESENCE_STATUSES = ("online", "idle", "dnd", "invisible")
MAX_MESSAGE_LENGTH = 4000


class Gateway(Iterator[dict[str, Any]]):
    """Blocking gateway connection with automatic background heartbeats.

    >>> with Bot().gateway() as gateway:
    ...     gateway.send_message("CHANNEL_ID", "Hello!")
    ...     for event in gateway:
    ...         print(event["op"], event.get("d"))
    """

    def __init__(self, base_url: str, token: str) -> None:
        if not token:
            raise GatewayError("A token is required to connect to the gateway")
        self.url = gateway_url(normalize_base_url(base_url))
        self._token = token
        self._socket: websocket.WebSocket | None = None
        self._heartbeat_thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._sequence = 0
        self._send_lock = threading.Lock()
        self.ready: dict[str, Any] | None = None

    def __repr__(self) -> str:
        return f"Gateway(url={self.url!r})"

    def __enter__(self) -> Gateway:
        self.connect()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def connect(self) -> dict[str, Any]:
        try:
            self._socket = websocket.create_connection(
                self.url, header={"Authorization": f"Bearer {self._token}"}, timeout=15,
                enable_multithread=True,
            )
            self._socket.settimeout(None)
            first = self._receive()
        except websocket.WebSocketBadStatusException as error:
            self.close()
            status = getattr(error, "status_code", "unknown")
            if status in (502, 503, 504):
                detail = ("The gateway's upstream service or reverse proxy is unavailable; "
                          "check the server's WebSocket upgrade routing and upstream health.")
            else:
                detail = "Check the bot token, gateway URL, and gateway authorization."
            raise GatewayError(f"The gateway refused the connection (HTTP {status}). {detail}") from None
        except Exception as error:
            self.close()
            raise GatewayError(f"Could not connect to the gateway: {error}") from None
        if not first or first.get("op") != "ready" or not isinstance(first.get("d"), dict):
            self.close()
            raise GatewayError("The gateway did not send a ready event")
        self.ready = first["d"]
        interval = self.ready.get("heartbeat_interval", 30000)
        seconds = max(1.0, float(interval) / 1000) if isinstance(interval, (int, float)) else 30.0
        self._heartbeat_thread = threading.Thread(target=self._heartbeat, args=(seconds,), daemon=True)
        self._heartbeat_thread.start()
        return self.ready

    def close(self) -> None:
        self._stop.set()
        if self._socket is not None:
            try:
                self._socket.close()
            except Exception:
                pass
            self._socket = None
        if self._heartbeat_thread and self._heartbeat_thread is not threading.current_thread():
            self._heartbeat_thread.join(timeout=1)
        self._heartbeat_thread = None

    def _heartbeat(self, seconds: float) -> None:
        while not self._stop.wait(seconds):
            self._sequence += 1
            try:
                self.send("heartbeat", self._sequence)
            except GatewayError:
                return

    def _receive(self) -> dict[str, Any] | None:
        if self._socket is None:
            return None
        try:
            raw = self._socket.recv()
        except websocket.WebSocketConnectionClosedException:
            return None
        if not raw:
            return None
        try:
            event = json.loads(raw)
        except ValueError:
            raise GatewayError("The gateway sent invalid JSON") from None
        if not isinstance(event, dict) or not isinstance(event.get("op"), str):
            raise GatewayError("The gateway sent an unexpected message")
        return event

    def __iter__(self) -> Gateway:
        return self

    def __next__(self) -> dict[str, Any]:
        if self._socket is None or self._stop.is_set():
            raise StopIteration
        event = self._receive()
        if event is None:
            self.close()
            raise StopIteration
        return event

    def send(self, op: str, data: Any = None) -> None:
        if self._socket is None or self._stop.is_set():
            raise GatewayError("The gateway is not connected")
        with self._send_lock:
            try:
                self._socket.send(json.dumps({"op": op, "d": data}))
            except Exception as error:
                raise GatewayError(f"Could not send gateway event: {error}") from None

    def send_message(self, channel_id: str, content: str, *, ephemeral: bool = False) -> None:
        text = str(content).strip()
        if not 1 <= len(text) <= MAX_MESSAGE_LENGTH:
            raise ValueError(f"A message must be 1 to {MAX_MESSAGE_LENGTH} characters long")
        self.send("message_send", {"channel_id": channel_id, "content": text, "ephemeral": bool(ephemeral)})

    def send_dm(self, channel_id: str, content: str, *, ephemeral: bool = False) -> None:
        text = str(content).strip()
        if not 1 <= len(text) <= MAX_MESSAGE_LENGTH:
            raise ValueError(f"A message must be 1 to {MAX_MESSAGE_LENGTH} characters long")
        self.send("dm_send", {"channel_id": channel_id, "content": text, "ephemeral": bool(ephemeral)})

    def typing_start(self, channel_id: str) -> None:
        self.send("typing_start", {"channel_id": channel_id})

    def typing_stop(self, channel_id: str) -> None:
        self.send("typing_stop", {"channel_id": channel_id})

    def set_presence(self, status: str) -> None:
        if status not in PRESENCE_STATUSES:
            raise ValueError(f"status must be one of {', '.join(PRESENCE_STATUSES)}")
        self.send("presence_update", {"status": status})
