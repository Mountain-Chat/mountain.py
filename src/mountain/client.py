"""Synchronous, beginner-friendly Mountain bot client."""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
import os
import threading
import time
from pathlib import Path
from urllib.parse import quote
from typing import Any, Callable

import requests

from dotenv import load_dotenv

from . import __version__
from ._urls import DEFAULT_BASE_URL, http_url, normalize_base_url
from .errors import APIError, MountainError
from .gateway import Gateway

load_dotenv()

log = logging.getLogger("mountain")


class Intents:
    """Gateway event subscriptions. All intents default to the safe public events."""

    def __init__(self, *, messages: bool = True, guilds: bool = True,
                 members: bool = False, presence: bool = False,
                 typing: bool = False) -> None:
        self.messages = bool(messages)
        self.guilds = bool(guilds)
        self.members = bool(members)
        self.presence = bool(presence)
        self.typing = bool(typing)

    @classmethod
    def default(cls) -> "Intents":
        return cls()

    @classmethod
    def all(cls) -> "Intents":
        return cls(members=True, presence=True, typing=True)

    @property
    def value(self) -> int:
        return ((1 if self.guilds else 0) | (2 if self.members else 0)
                | (4 if self.presence else 0) | (8 if self.messages else 0)
                | (16 if self.typing else 0))


class Context:
    """Context passed to command callbacks."""

    def __init__(self, bot: "Bot", message: dict[str, Any]) -> None:
        self.bot = bot
        self.message = message
        self.channel_id = str(message.get("channel_id", ""))
        self.author_id = str(message.get("author_id", ""))
        self.content = str(message.get("text", message.get("content", "")))
        self.command = message.get("command")
        command_data = self.command if isinstance(self.command, dict) else {}
        self.args = [str(value) for value in command_data.get("arguments", [])]
        self.argv = self.args.copy()
        self.command_name = str(command_data.get("name", ""))

    async def send(self, content: str) -> dict[str, Any]:
        return await self.bot.send_message(self.channel_id, content)

    async def _send_reply(self, content: str) -> dict[str, Any]:
        reply_id = self.message.get("id")
        return await self.bot.send_message(self.channel_id, content, reply_to=str(reply_id) if reply_id else None)

    def reply(self, content: str):
        """Yapper-style sync reply helper that preserves the referenced message."""
        if self.bot._loop is None:
            raise MountainError("The bot event loop is not running")
        try:
            running_loop = asyncio.get_running_loop()
        except RuntimeError:
            running_loop = None
        if running_loop is self.bot._loop:
            task = running_loop.create_task(self._send_reply(content))
            task.add_done_callback(self.bot._log_reply_result)
            return task
        return asyncio.run_coroutine_threadsafe(self._send_reply(content), self.bot._loop)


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
        command_prefix: str = "/",
        prefix: str | None = None,
        intents: Intents | None = None,
    ) -> None:
        load_dotenv(Path.cwd() / ".env")
        self.base_url = normalize_base_url(base_url)
        self._token = token or os.getenv("MOUNTAIN_BOT_TOKEN")
        self.timeout = timeout
        if prefix is not None:
            command_prefix = prefix
        if not isinstance(command_prefix, str) or not command_prefix:
            raise ValueError("command_prefix must be a non-empty string")
        self.command_prefix = command_prefix
        self.intents = intents or Intents.default()
        self._events: dict[str, list[Callable[..., Any]]] = {}
        self._commands: dict[str, Callable[..., Any]] = {}
        self._command_descriptions: dict[str, str] = {}
        self._command_options: dict[str, list[dict[str, Any]]] = {}
        self._gateway: Gateway | None = None
        self._gateway_thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._ready_event: asyncio.Event | None = None
        self._closed_event: asyncio.Event | None = None
        self._ready = False
        self._closed = True
        self.user: dict[str, Any] | None = None

    def __repr__(self) -> str:
        return f"Bot(base_url={self.base_url!r}, token={'set' if self._token else 'unset'})"

    def _log_reply_result(self, task: asyncio.Future) -> None:
        if task.cancelled():
            return
        error = task.exception()
        if error is not None:
            log.error("Could not send bot reply", exc_info=(type(error), error, error.__traceback__))
            if self._loop is not None and not self._loop.is_closed():
                asyncio.run_coroutine_threadsafe(self._report_runtime_error(error, "reply"), self._loop)

    async def _report_runtime_error(self, error: Exception, event_name: str,
                                   callback_name: str = "") -> None:
        name = callback_name or event_name
        try:
            await asyncio.to_thread(self.request, "POST", "bot/logs", {
                "level": "error", "event": event_name[:80],
                "message": f"{name}: {type(error).__name__}: {error}"[:2000],
                "details": {"callback": callback_name, "exception": type(error).__name__},
            })
        except Exception:
            log.warning("Could not send %s error to Mountain", event_name, exc_info=True)

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json", "User-Agent": f"mountain.py/{__version__}"}
        if self._token:
            headers["Authorization"] = f"Bot {self._token}"
        return headers

    def request(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        """Send a REST request, retrying transient failures and rate limits."""
        url = http_url(self.base_url, path)
        for attempt in range(5):
            try:
                response = requests.request(
                    method, url, headers=self._headers(), json=body,
                    timeout=self.timeout, allow_redirects=False,
                )
            except requests.RequestException as error:
                if attempt == 4:
                    raise MountainError(f"Could not reach Mountain API: {error}") from None
                time.sleep(min(2 ** attempt, 8))
                continue
            try:
                payload = response.json()
            except ValueError:
                payload = None
            if 300 <= response.status_code < 400:
                raise MountainError("The API redirected the request; check base_url")
            detail = payload.get("error", {}) if isinstance(payload, dict) else {}
            retry_after = getattr(response, "headers", {}).get("Retry-After")
            if retry_after is None and isinstance(payload, dict):
                retry_after = payload.get("retry_after", detail.get("retry_after"))
            try:
                retry_seconds = max(0.0, float(retry_after)) if retry_after is not None else min(2 ** attempt, 8)
            except (TypeError, ValueError):
                retry_seconds = min(2 ** attempt, 8)
            if response.status_code == 429 and attempt < 4:
                time.sleep(min(max(retry_seconds, 0.1), 60.0))
                continue
            if response.status_code in {500, 502, 503, 504} and attempt < 4:
                time.sleep(min(2 ** attempt, 8))
                continue
            if response.status_code >= 400:
                raise APIError(
                    response.status_code,
                    str(detail.get("code", "http_error")),
                    str(detail.get("message", response.reason or "Request failed")),
                    retry_after=retry_seconds if response.status_code == 429 else None,
                )
            return payload
        raise MountainError("The API request could not be completed")

    def discover(self) -> dict[str, Any]:
        return self.request("GET", "")

    def health(self) -> bool:
        return self.request("GET", "healthz").get("status") == "ok"

    def me(self) -> dict[str, Any]:
        return self.request("GET", "auth/me")

    async def fetch_user(self, user_id: str) -> dict[str, Any]:
        _validate_id(user_id, "user_id")
        return (await asyncio.to_thread(
            self.request, "GET", f"users/{quote(user_id, safe='')}"
        ))["user"]

    async def fetch_current_user(self) -> dict[str, Any]:
        profile = (await asyncio.to_thread(self.request, "GET", "users/@me"))["user"]
        profile.setdefault("name", profile.get("display_name") or profile.get("username", "Bot"))
        self.user = profile
        return profile

    async def fetch_channels(self) -> list[dict[str, Any]]:
        return (await asyncio.to_thread(self.request, "GET", "channels"))["channels"]

    async def fetch_channel(self, channel_id: str) -> dict[str, Any]:
        _validate_id(channel_id, "channel_id")
        return (await asyncio.to_thread(
            self.request, "GET", f"channels/{quote(channel_id, safe='')}"
        ))["channel"]

    async def fetch_messages(self, channel_id: str, *, limit: int = 50) -> list[dict[str, Any]]:
        _validate_id(channel_id, "channel_id")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
            raise ValueError("limit must be an integer from 1 to 100")
        result = await asyncio.to_thread(
            self.request, "GET",
            f"channels/{quote(channel_id, safe='')}/messages?limit={limit}",
        )
        return result["messages"]

    def fetch_commands(self) -> list[dict[str, Any]]:
        """Return the command definitions currently registered for this bot."""
        result = self.request("GET", "bot/commands")
        commands = result.get("commands", [])
        return commands if isinstance(commands, list) else []

    def fetch_command_prefix(self) -> str:
        return self.request("GET", "bot")["command_prefix"]

    def set_command_prefix(self, prefix: str) -> str:
        if not isinstance(prefix, str) or not 1 <= len(prefix) <= 8 or any(ch.isspace() for ch in prefix):
            raise ValueError("prefix must be 1–8 non-whitespace characters")
        self.command_prefix = prefix
        return self.request("PATCH", "bot", {"command_prefix": prefix})["command_prefix"]

    async def send_message(self, channel_id: str, content: str, *, reply_to: str | None = None) -> dict[str, Any]:
        _validate_id(channel_id, "channel_id")
        if not isinstance(content, str) or not content.strip():
            raise ValueError("content must not be empty")
        body: dict[str, Any] = {"content": content}
        if reply_to:
            _validate_id(reply_to, "reply_to")
            body["reply_to"] = reply_to
        return (await asyncio.to_thread(
            self.request, "POST", f"channels/{quote(channel_id, safe='')}/messages", body,
        ))["message"]

    async def edit_message(self, channel_id: str, message_id: str, content: str) -> dict[str, Any]:
        _validate_id(channel_id, "channel_id")
        _validate_id(message_id, "message_id")
        if not isinstance(content, str) or not content.strip():
            raise ValueError("content must not be empty")
        path = f"channels/{quote(channel_id, safe='')}/messages/{quote(message_id, safe='')}"
        return (await asyncio.to_thread(self.request, "PATCH", path, {"content": content}))["message"]

    async def delete_message(self, channel_id: str, message_id: str) -> bool:
        _validate_id(channel_id, "channel_id")
        _validate_id(message_id, "message_id")
        path = f"channels/{quote(channel_id, safe='')}/messages/{quote(message_id, safe='')}"
        result = await asyncio.to_thread(self.request, "DELETE", path)
        return bool(result.get("ok"))

    def event(self, callback: Callable[..., Any]) -> Callable[..., Any]:
        """Register one event handler using discord.py's @bot.event convention."""
        name = getattr(callback, "__name__", "")
        if not name.startswith("on_"):
            raise TypeError("Event handlers must be named on_<event>")
        self._events[name[3:]] = [callback]
        return callback

    def listen(self, name: str | None = None):
        """Register an additional event listener using @bot.listen()."""
        def decorator(callback: Callable[..., Any]) -> Callable[..., Any]:
            event_name = name or getattr(callback, "__name__", "").removeprefix("on_")
            if not event_name:
                raise TypeError("A listener name is required")
            self._events.setdefault(event_name, []).append(callback)
            return callback
        return decorator

    def on(self, event_name: str):
        """Yapper-style event decorator; equivalent to @bot.listen(event_name)."""
        return self.listen(event_name)

    def command(self, name: str | None = None, description: str = "", *,
                options: list[dict[str, Any]] | None = None):
        """Register a command and optional Discord-style application-command options.

        Existing two-argument decorators remain unchanged. Options are metadata
        sent to Mountain when the bot synchronizes its command registry.
        """
        normalized_options = _normalize_command_options(options or [])

        def decorator(callback: Callable[..., Any]) -> Callable[..., Any]:
            command_name = name or callback.__name__
            if (not command_name or len(command_name) > 32 or not command_name.isascii()
                    or any(not (ch.isalnum() or ch in "_-") for ch in command_name)):
                raise ValueError("Command names must be 1–32 letters, numbers, underscores, or hyphens")
            key = command_name.lower()
            self._commands[key] = callback
            self._command_descriptions[key] = str(description or "")[:100]
            self._command_options[key] = normalized_options
            if self._ready and self._loop is not None:
                asyncio.run_coroutine_threadsafe(self._sync_commands(), self._loop)
            return callback
        return decorator

    async def _invoke(self, callback: Callable[..., Any], *args: Any) -> None:
        try:
            if inspect.iscoroutinefunction(callback):
                await callback(*args)
            else:
                result = await asyncio.to_thread(callback, *args)
                if inspect.isawaitable(result):
                    await result
        except Exception as error:
            callback_name = getattr(callback, "__name__", str(callback))
            log.exception("Unhandled exception in bot callback %s", callback_name)
            await self._report_runtime_error(error, "callback", callback_name)
            for handler in list(self._events.get("error", ())):
                try:
                    if inspect.iscoroutinefunction(handler):
                        await handler(getattr(callback, "__name__", "callback"), *args)
                    else:
                        result = await asyncio.to_thread(
                            handler, getattr(callback, "__name__", "callback"), *args,
                        )
                        if inspect.isawaitable(result):
                            await result
                except Exception:
                    log.exception("Unhandled exception in bot error handler")

    async def _dispatch(self, event_name: str, *args: Any) -> None:
        callbacks = list(self._events.get(event_name, ()))
        callbacks += list(self._events.get("event", ()))
        for callback in callbacks:
            await self._invoke(callback, *args)
        if event_name in {"dm_message", "message_create", "command_message"} and args:
            message = args[0]
            await self._dispatch("message", message)
            command = message.get("command") if isinstance(message, dict) else None
            if isinstance(command, dict):
                command_name = str(command.get("name", "")).lower()
                callback = self._commands.get(command_name)
                if callback is not None:
                    context = Context(self, message)
                    values = command.get("arguments", [])
                    if not isinstance(values, list):
                        values = []
                    context.args = [str(value) for value in values]
                    context.argv = context.args.copy()
                    await self._invoke(callback, context)

    def _dispatch_from_thread(self, event: dict[str, Any]) -> None:
        if self._loop is None:
            return
        name = str(event.get("t", event.get("op", "event")))
        name = {
            "MESSAGE_CREATE": "message_create",
            "MESSAGE_UPDATE": "message_update",
            "MESSAGE_DELETE": "message_delete",
            "PRESENCE_UPDATE": "presence_update",
            "PRESENCE_SNAPSHOT": "presence_snapshot",
            "TYPING_START": "typing_start",
            "TYPING_STOP": "typing_stop",
        }.get(name, name.lower())
        data = event.get("d")
        asyncio.run_coroutine_threadsafe(self._dispatch(name, data), self._loop)

    def _gateway_worker(self, reconnect: bool) -> None:
        delay = 1.0
        while not self._stop.is_set():
            gateway = self.gateway()
            self._gateway = gateway
            try:
                ready = gateway.connect()
                delay = 1.0
                self._ready = True
                if self._loop and self._ready_event:
                    self._loop.call_soon_threadsafe(self._ready_event.set)
                asyncio.run_coroutine_threadsafe(self._dispatch("ready"), self._loop)
                for event in gateway:
                    if self._stop.is_set():
                        break
                    self._dispatch_from_thread(event)
            except Exception as error:
                log.warning("Gateway connection interrupted: %s", error)
                if self._loop:
                    asyncio.run_coroutine_threadsafe(self._report_runtime_error(error, "gateway"), self._loop)
                    asyncio.run_coroutine_threadsafe(self._dispatch("disconnect", error), self._loop)
            finally:
                self._ready = False
                gateway.close()
                self._gateway = None
            if not reconnect or self._stop.is_set():
                break
            self._stop.wait(delay)
            delay = min(delay * 2, 60.0)
        if self._loop and self._closed_event:
            self._loop.call_soon_threadsafe(self._closed_event.set)

    async def _sync_commands(self) -> None:
        commands = [{
            "name": name,
            "description": self._command_descriptions.get(name, ""),
            "options": self._command_options.get(name, []),
        } for name in sorted(self._commands)]
        await asyncio.to_thread(self.request, "PUT", "bot/commands", {"commands": commands})

    async def login(self, token: str | None = None) -> dict[str, Any]:
        """Validate credentials without opening a gateway connection."""
        if token:
            self._token = token
        if not self._token:
            raise MountainError("Pass a bot token or set MOUNTAIN_BOT_TOKEN")
        return await self.fetch_current_user()

    async def start(self, token: str | None = None, *, reconnect: bool = True) -> None:
        """Connect and keep the bot running until close() is awaited."""
        self._loop = asyncio.get_running_loop()
        self._ready_event = asyncio.Event()
        self._closed_event = asyncio.Event()
        self._stop.clear()
        self._closed = False
        delay = 1.0
        while not self._stop.is_set():
            try:
                await self.login(token)
                await self._sync_commands()
                break
            except APIError as error:
                if error.status in {400, 401, 403} or not reconnect:
                    self._closed = True
                    raise
                log.warning("Temporary API login failure: %s", error)
            except Exception as error:
                if not reconnect:
                    self._closed = True
                    raise
                log.warning("Temporary API login failure: %s", error)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 60.0)
        if self._stop.is_set():
            self._closed = True
            self._closed_event.set()
            return
        self._gateway_thread = threading.Thread(
            target=self._gateway_worker, args=(reconnect,),
            name="mountain-gateway", daemon=True,
        )
        self._gateway_thread.start()
        await self._closed_event.wait()
        self._closed = True

    def run(self, token: str | None = None, *, reconnect: bool = True) -> None:
        """Run the bot from a normal script, isolating callback failures."""
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            asyncio.run(self.start(token, reconnect=reconnect))
            return
        raise RuntimeError("Bot.run() cannot run inside an active event loop; use await bot.start()")

    async def wait_until_ready(self) -> None:
        if self._ready_event is not None:
            await self._ready_event.wait()

    def is_ready(self) -> bool:
        return self._ready

    def is_closed(self) -> bool:
        return self._closed

    async def close(self) -> None:
        self._stop.set()
        if self._gateway is not None:
            self._gateway.close()
        thread = self._gateway_thread
        if thread is not None and thread.is_alive():
            await asyncio.to_thread(thread.join, 5.0)
        self._closed = True
        if self._closed_event is not None:
            self._closed_event.set()

    async def change_presence(self, status: str) -> None:
        """Update this bot's presence while its gateway connection is active."""
        if status not in ("online", "idle", "dnd", "invisible"):
            raise ValueError("status must be one of online, idle, dnd, invisible")
        gateway = self._gateway
        if gateway is None or not self._ready:
            raise MountainError("The bot must be connected before changing presence")
        await asyncio.to_thread(gateway.set_presence, status)

    def gateway(self) -> Gateway:
        if not self._token:
            raise MountainError("Set MOUNTAIN_BOT_TOKEN or pass a token to Bot()")
        return Gateway(self.base_url, self._token, intents=self.intents.value)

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
        command_prefix: str = "/",
        intents: Intents | None = None,
    ) -> None:
        if isinstance(base_url_or_token, str) and "://" in base_url_or_token:
            super().__init__(token, base_url=base_url_or_token, timeout=timeout,
                             command_prefix=command_prefix, intents=intents)
        else:
            super().__init__(base_url_or_token or token, base_url=base_url, timeout=timeout,
                             command_prefix=command_prefix, intents=intents)


def _normalize_command_options(options: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Validate and detach command option metadata before it is sent to the API."""
    if not isinstance(options, list) or len(options) > 25:
        raise ValueError("Command options must be a list containing at most 25 entries")
    normalized: list[dict[str, Any]] = []
    for option in options:
        if not isinstance(option, dict):
            raise TypeError("Each command option must be a dictionary")
        name = option.get("name")
        description = option.get("description", "")
        if (not isinstance(name, str) or not name or len(name) > 32
                or not name.isascii() or not all(ch.isalnum() or ch in "_-" for ch in name)
                or not isinstance(description, str) or len(description) > 100):
            raise ValueError("Command option names and descriptions are invalid")
        try:
            copied = json.loads(json.dumps(option))
        except (TypeError, ValueError) as error:
            raise TypeError("Command options must contain JSON-compatible values") from error
        normalized.append(copied)
    return normalized
