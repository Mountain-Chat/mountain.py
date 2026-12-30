import asyncio
import json
import os
from unittest.mock import patch

import pytest

from mountain import APIError, Bot, Client, Context, Gateway, GatewayError, Intents, MountainError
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


def test_version_fallback_is_package_local():
    from pathlib import Path
    import mountain
    from mountain import _version

    package = Path(mountain.__file__).parent
    assert _version.__version__ == "0.8.0"
    init_source = Path(mountain.__file__).read_text(encoding="utf-8")
    assert "tomllib" not in init_source and "tomli" not in init_source
    assert (package / "_version.py").is_file()
    assert isinstance(_version.__version__, str) and _version.__version__


def test_sync_http_methods_and_default_base_url():
    bot = Bot(TOKEN)
    assert bot.base_url == "https://api.mountain.rustdactyl.tech"
    def fake_request(method, url, **kwargs):
        assert method == "GET"
        assert url == "https://api.mountain.rustdactyl.tech/v1/auth/me"
        assert kwargs["headers"]["Authorization"] == f"Bot {TOKEN}"
        assert kwargs["headers"]["User-Agent"] == "mountain.py/0.8.0"
        assert kwargs["headers"]["User-Agent"].startswith("mountain.py/")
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


def test_gateway_identifies_with_discord_opcodes_and_dispatches_events():
    fake = FakeSocket([
        {"op": 10, "d": {"heartbeat_interval": 60000}},
        {"op": 0, "t": "READY", "s": 1, "d": {"session_id": "s1"}},
        {"op": 0, "t": "MESSAGE_CREATE", "s": 2, "d": {"content": "hi"}},
    ])
    with patch("mountain.gateway.websocket.create_connection", return_value=fake):
        gateway = Gateway("https://example.com", TOKEN)
        assert gateway.connect()["session_id"] == "s1"
        gateway.set_presence("idle")
        event = next(gateway)
        assert event["t"] == "MESSAGE_CREATE"
        assert fake.sent[0]["op"] == 2
        assert fake.sent[0]["d"]["token"] == TOKEN
        assert fake.sent[0]["d"]["intents"] == 31
        assert fake.sent[1] == {"op": 3, "d": {"status": "idle"}}
        gateway.close()
    assert fake.closed


def test_gateway_validates_presence_opcode():
    fake = FakeSocket([
        {"op": 10, "d": {"heartbeat_interval": 60000}},
        {"op": 0, "t": "READY", "s": 1, "d": {"session_id": "s1"}},
    ])
    with patch("mountain.gateway.websocket.create_connection", return_value=fake):
        with Gateway("https://example.com", TOKEN) as gateway:
            with pytest.raises(ValueError):
                gateway.set_presence("busy")
            gateway.set_presence("idle")
            assert fake.sent[-1] == {"op": 3, "d": {"status": "idle"}}


def test_urls_and_token_requirements():
    assert normalize_base_url(DEFAULT_BASE_URL) == "https://api.mountain.rustdactyl.tech"
    assert gateway_url(normalize_base_url(DEFAULT_BASE_URL)) == "wss://api.mountain.rustdactyl.tech/v1/gateway"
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
        bot.set_command_prefix("two words")


def test_bot_event_errors_are_isolated_and_later_listeners_continue():
    import asyncio

    bot = Bot(TOKEN)
    seen = []

    @bot.event
    async def on_message(message):
        raise RuntimeError("user callback failed")

    @bot.on("message")
    def observe(message):
        seen.append(message["id"])

    asyncio.run(bot._dispatch("message_create", {"id": "message_1"}))
    assert seen == ["message_1"]


def test_bot_supports_yapper_style_sync_commands_and_discord_style_async_events():
    import asyncio

    bot = Bot(TOKEN, command_prefix="!")
    seen = []

    @bot.command("ping", "Check the bot")
    def ping(msg):
        seen.append((msg.channel_id, msg.author_id, msg.command["name"], msg.args, msg.argv))

    async def dispatch():
        await bot._dispatch("command_message", {
            "channel_id": "channel_1",
            "author_id": "user_1",
            "command": {"name": "ping", "arguments": ["one", "two"]},
        })

    asyncio.run(dispatch())
    assert seen == [("channel_1", "user_1", "ping", ["one", "two"], ["one", "two"])]


def test_async_command_reply_schedules_send_and_current_user_has_name_alias():
    import asyncio
    from mountain import Context

    bot = Bot(TOKEN)
    sent = []

    async def fake_send(channel_id, content, *, reply_to=None):
        sent.append((channel_id, content, reply_to))
        return {"id": "message_2"}

    bot.send_message = fake_send

    async def exercise():
        bot._loop = asyncio.get_running_loop()
        context = Context(bot, {"id": "message_1", "channel_id": "channel_1", "author_id": "user_1"})
        task = context.reply("Pong!")
        assert isinstance(task, asyncio.Task)
        await task
        return sent

    assert asyncio.run(exercise()) == [("channel_1", "Pong!", "message_1")]


def test_python_example_constructor_and_event_decorators():
    bot = Bot(command_prefix="/", intents=Intents.default())

    @bot.event
    async def on_ready():
        pass

    @bot.command("ping", "Check whether the bot is online")
    async def ping(msg):
        msg.reply("Pong!")

    assert "ready" in bot._events
    assert "ping" in bot._commands


def test_on_ready_handler_uses_standard_zero_argument_signature():
    import asyncio

    bot = Bot(TOKEN)
    seen = []

    @bot.event
    async def on_ready():
        seen.append("ready")

    asyncio.run(bot._dispatch("ready"))
    assert seen == ["ready"]


def test_bot_can_change_presence_while_gateway_is_connected():
    bot = Bot(TOKEN)
    calls = []

    class FakeGateway:
        def set_presence(self, status):
            calls.append(status)

    bot._gateway = FakeGateway()
    bot._ready = True
    asyncio.run(bot.change_presence("idle"))
    assert calls == ["idle"]

    with pytest.raises(ValueError):
        asyncio.run(bot.change_presence("busy"))



def test_bot_can_fetch_registered_command_definitions():
    bot = Bot(TOKEN, base_url="https://custom.example/api")
    def fake_request(method, url, **kwargs):
        assert method == "GET"
        assert url == "https://custom.example/api/v1/bot/commands"
        assert kwargs["headers"]["Authorization"] == f"Bot {TOKEN}"
        return Response({"commands": [{"name": "ping", "description": "Check status", "options": []}]})
    with patch("mountain.client.requests.request", fake_request):
        assert bot.fetch_commands() == [{"name": "ping", "description": "Check status", "options": []}]
def test_command_options_are_synced_without_changing_legacy_decorator_behavior():
    import asyncio

    bot = Bot(TOKEN)
    captured = []

    @bot.command("lookup", "Find a record", options=[{
        "type": 3, "name": "query", "description": "Text to search", "required": True,
    }])
    async def lookup(ctx):
        return ctx.args

    @bot.command("ping", "Legacy command")
    async def ping(ctx):
        return ctx.reply("pong")

    def fake_request(method, path, payload=None):
        captured.append((method, path, payload))
        return {"registered": len(payload["commands"])}

    bot.request = fake_request
    asyncio.run(bot._sync_commands())
    assert captured[0][0:2] == ("PUT", "bot/commands")
    commands = {item["name"]: item for item in captured[0][2]["commands"]}
    assert commands["lookup"]["options"] == [{
        "type": 3, "name": "query", "description": "Text to search", "required": True,
    }]
    assert commands["ping"]["options"] == []


def test_command_options_reject_invalid_metadata():
    bot = Bot(TOKEN)
    with pytest.raises(ValueError):
        bot.command("lookup", options=[{"name": "x" * 33}])
    with pytest.raises(ValueError):
        bot.command("lookup", options=[{"name": "x"}] * 26)



def test_bot_accepts_legacy_prefix_keyword_alias():
    bot = Bot(TOKEN, prefix="!")
    assert bot.command_prefix == "!"
