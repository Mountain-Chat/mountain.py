import json
import os
from unittest.mock import patch

import pytest

from mountain import APIError, Bot, Client, Gateway, GatewayError, MountainError
from mountain._urls import DEFAULT_BASE_URL, gateway_url, normalize_base_url

TOKEN = "secret-token"


class Response:
    status_code = 200
    reason = "OK"
    def __init__(self, payload, status_code=200):
        self.payload = payload
        self.status_code = status_code
    def json(self): return self.payload


class FakeSocket:
    def __init__(self, events):
        self.events = list(events)
        self.sent = []
        self.closed = False
    def settimeout(self, value): pass
    def recv(self): return json.dumps(self.events.pop(0)) if self.events else ""
    def send(self, value): self.sent.append(json.loads(value))
    def close(self): self.closed = True


def test_sync_http_methods_and_default_base_url():
    bot = Bot(TOKEN)
    assert bot.base_url == "https://mountain.rustdactyl.tech/api"
    def fake_request(method, url, **kwargs):
        assert method == "GET"
        assert url == "https://mountain.rustdactyl.tech/api/v1/auth/me"
        assert kwargs["headers"]["Authorization"] == f"Bearer {TOKEN}"
        return Response({"id": "bot_1", "type": "bot", "scopes": []})
    with patch("mountain.client.requests.request", fake_request):
        assert bot.me()["type"] == "bot"
    assert Client(TOKEN)._token == TOKEN
    assert Client("https://custom.example/api", TOKEN).base_url == "https://custom.example/api"
    assert TOKEN not in repr(bot)


def test_token_can_be_loaded_from_environment_or_passed_explicitly(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("MOUNTAIN_BOT_TOKEN=from-dotenv\n")
    from dotenv import load_dotenv
    with patch.dict(os.environ, {}, clear=True):
        load_dotenv(dotenv_path=tmp_path / ".env", override=True)
        bot = Bot()
        assert bot._token == "from-dotenv"
        with patch.dict(os.environ, {"MOUNTAIN_BOT_TOKEN": "exported-token"}):
            assert Bot()._token == "exported-token"
        assert Bot("explicit-token")._token == "explicit-token"


def test_api_error_preserves_code_and_status():
    response = Response({"error": {"code": "unauthorized", "message": "Bad token"}}, status_code=401)
    response.reason = "Unauthorized"
    with patch("mountain.client.requests.request", return_value=response):
        with pytest.raises(APIError) as caught:
            Bot(TOKEN, base_url="https://example.com").me()
    assert caught.value.status == 401
    assert caught.value.code == "unauthorized"


def test_gateway_sync_iteration_and_ephemeral_send():
    fake = FakeSocket([{"op": "ready", "d": {"heartbeat_interval": 60000}}, {"op": "dm_message", "d": {"content": "hi"}}])
    with patch("mountain.gateway.websocket.create_connection", return_value=fake):
        gateway = Gateway("https://example.com", TOKEN)
        assert gateway.connect()["heartbeat_interval"] == 60000
        gateway.send_dm("c1", "private", ephemeral=True)
        gateway.send_message("group_1", "group message")
        assert next(gateway)["op"] == "dm_message"
        assert fake.sent[0] == {"op": "dm_send", "d": {"channel_id": "c1", "content": "private", "ephemeral": True}}
        assert fake.sent[1] == {"op": "message_send", "d": {"channel_id": "group_1", "content": "group message", "ephemeral": False}}
        gateway.close()
    assert fake.closed


def test_gateway_validates_messages_and_presence():
    fake = FakeSocket([{"op": "ready", "d": {"heartbeat_interval": 60000}}])
    with patch("mountain.gateway.websocket.create_connection", return_value=fake):
        with Gateway("https://example.com", TOKEN) as gateway:
            with pytest.raises(ValueError):
                gateway.send_message("c1", "  ")
            with pytest.raises(ValueError):
                gateway.set_presence("busy")
            gateway.send_dm("c1", "hello", ephemeral=True)
            assert fake.sent[0]["d"]["ephemeral"] is True


def test_urls_and_token_requirements():
    assert normalize_base_url(DEFAULT_BASE_URL) == "https://mountain.rustdactyl.tech/api"
    assert gateway_url(normalize_base_url(DEFAULT_BASE_URL)) == "wss://mountain.rustdactyl.tech/api/v1/gateway"
    assert normalize_base_url("https://custom.example/api/") == "https://custom.example/api"
    for bad in ("ftp://x", "example.com", "https://user:pw@example.com", "https://x.com/?a=1"):
        with pytest.raises(MountainError):
            normalize_base_url(bad)
    with patch.dict(os.environ, {}, clear=True):
        with pytest.raises(MountainError):
            Bot().gateway()


def test_bot_command_prefix_read_and_update():
    bot = Bot(TOKEN, base_url="https://custom.example/api")
    def fake_request(method, url, **kwargs):
        assert url == "https://custom.example/api/v1/bot"
        if method == "GET":
            return Response({"command_prefix": "/"})
        assert method == "PATCH"
        assert kwargs["json"] == {"command_prefix": "!"}
        return Response({"command_prefix": "!"})
    with patch("mountain.client.requests.request", fake_request):
        assert bot.fetch_command_prefix() == "/"
        assert bot.set_command_prefix("!") == "!"
    with pytest.raises(ValueError):
        bot.command_prefix("two words")



def test_bot_profile_returns_limited_application_metadata():
    bot = Bot(TOKEN, base_url="https://custom.example/api")
    def fake_request(method, url, **kwargs):
        if url.endswith("/auth/me"):
            return Response({"id": "bot_1", "type": "bot", "scopes": ["identity:read"]})
        assert url.endswith("/bot/profile")
        return Response({"bot": {
            "id": "bot_1", "owner_id": "owner_1", "name": "Shapes",
            "username": "Shapes#1234", "display_name": "Shapes",
            "server_count": 2, "user_install_count": 3,
        }})
    with patch("mountain.client.requests.request", fake_request):
        profile = bot.bot_profile()
    assert profile["owner_id"] == "owner_1"
    assert profile["server_count"] == 2
    assert profile["user_install_count"] == 3



def test_bot_event_errors_are_isolated_and_later_listeners_continue():
    import asyncio

    bot = Bot(TOKEN)
    seen = []

    @bot.event
    async def on_message(message):
        raise RuntimeError("user callback failed")

    @bot.listen("message")
    def observe(message):
        seen.append(message["id"])

    asyncio.run(bot._dispatch("dm_message", {"id": "message_1"}))
    assert seen == ["message_1"]


def test_bot_supports_yapper_style_sync_commands_and_discord_style_async_events():
    import asyncio

    bot = Bot(TOKEN, command_prefix="!")
    seen = []

    @bot.command("ping", "Check the bot")
    def ping(ctx):
        seen.append((ctx.channel_id, ctx.author_id, ctx.command["name"]))

    async def dispatch():
        await bot._dispatch("command_message", {
            "channel_id": "channel_1",
            "author_id": "user_1",
            "command": {"name": "ping", "arguments": []},
        })

    asyncio.run(dispatch())
    assert seen == [("channel_1", "user_1", "ping")]
