from __future__ import annotations

import asyncio

from mountain import Bot, Context


def test_registered_commands_are_published_to_mountain(monkeypatch):
    bot = Bot("mtc_test_token")
    captured = {}

    def request(method, path, body=None):
        captured.update(method=method, path=path, body=body)
        return {"registered": len(body["commands"])}

    monkeypatch.setattr(bot, "request", request)

    @bot.command("hello", "Say hello")
    def hello(ctx):
        return None

    asyncio.run(bot._sync_commands())
    assert captured == {
        "method": "PUT",
        "path": "bot/commands",
        "body": {"commands": [{"name": "hello", "description": "Say hello", "options": []}]},
    }


def test_context_reply_preserves_the_message_reference(monkeypatch):
    bot = Bot("mtc_test_token")
    captured = {}

    async def send_message(channel_id, content, *, reply_to=None):
        captured.update(channel_id=channel_id, content=content, reply_to=reply_to)
        return {"ok": True}

    monkeypatch.setattr(bot, "send_message", send_message)
    context = Context(bot, {"id": "message_123", "channel_id": "channel_456"})
    asyncio.run(context._send_reply("Pong!"))
    assert captured == {
        "channel_id": "channel_456", "content": "Pong!", "reply_to": "message_123",
    }


def test_callback_exceptions_are_sent_to_bot_runtime_logs(monkeypatch):
    bot = Bot("mtc_test_token")
    captured = []

    def request(method, path, body=None):
        captured.append((method, path, body))
        return {"logged": True}

    monkeypatch.setattr(bot, "request", request)

    def broken(_context):
        raise RuntimeError("handler failed")

    asyncio.run(bot._invoke(broken, object()))
    assert captured
    method, path, payload = captured[0]
    assert method == "POST" and path == "bot/logs"
    assert payload["level"] == "error"
    assert "RuntimeError" in payload["message"]
