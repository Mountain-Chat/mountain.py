import asyncio
import json

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from mountain import APIError, Client, Gateway, GatewayError, MountainError
from mountain._urls import gateway_url, normalize_base_url

TOKEN = "secret-token"


def make_app() -> web.Application:
    async def discovery(_: web.Request) -> web.Response:
        return web.json_response({"name": "Mountain API", "version": 1})

    async def health(_: web.Request) -> web.Response:
        return web.json_response({"status": "ok"})

    async def me(request: web.Request) -> web.Response:
        if request.headers.get("Authorization") != f"Bearer {TOKEN}":
            return web.json_response(
                {"error": {"code": "unauthorized", "message": "A valid bearer token is required."}},
                status=401,
            )
        return web.json_response({"id": "bot_1", "type": "bot", "scopes": ["identity:read"]})

    async def gateway(request: web.Request) -> web.StreamResponse:
        if request.headers.get("Authorization") != f"Bearer {TOKEN}":
            return web.Response(status=401)
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        await ws.send_json({"op": "ready", "d": {"session_id": "s1", "heartbeat_interval": 1000}})
        async for message in ws:
            data = json.loads(message.data)
            await ws.send_json({"op": "echo", "d": data})
        return ws

    app = web.Application()
    app.router.add_get("/v1", discovery)
    app.router.add_get("/v1/healthz", health)
    app.router.add_get("/v1/auth/me", me)
    async def user(request: web.Request) -> web.Response:
        return web.json_response({"user": {"id": request.match_info["user_id"], "username": "peer"}})
    async def channels(_: web.Request) -> web.Response:
        return web.json_response({"channels": [{"id": "c1", "kind": "dm"}]})
    async def channel(request: web.Request) -> web.Response:
        return web.json_response({"channel": {"id": request.match_info["channel_id"], "kind": "dm"}})
    async def channel_messages(request: web.Request) -> web.Response:
        return web.json_response({"messages": [{"id": "m1", "text": "hello"}], "limit": int(request.query.get("limit", "50")), "has_more": False})
    app.router.add_get("/v1/users/{user_id}", user)
    app.router.add_get("/v1/channels", channels)
    app.router.add_get("/v1/channels/{channel_id}", channel)
    app.router.add_get("/v1/channels/{channel_id}/messages", channel_messages)
    app.router.add_get("/v1/gateway", gateway)
    return app


def run(coro_factory):
    async def runner():
        server = TestServer(make_app())
        await server.start_server()
        try:
            return await coro_factory(str(server.make_url("")).rstrip("/"))
        finally:
            await server.close()

    return asyncio.run(runner())


def test_http_endpoints() -> None:
    async def scenario(base: str) -> None:
        async with Client(base, TOKEN) as client:
            assert (await client.discover())["name"] == "Mountain API"
            assert await client.health() is True
            assert (await client.me())["type"] == "bot"
            assert (await client.user("peer_1"))["username"] == "peer"
            assert (await client.channels())[0]["id"] == "c1"
            assert (await client.channel("c1"))["kind"] == "dm"
            assert (await client.messages("c1", limit=20))[0]["text"] == "hello"

    run(scenario)


def test_api_error_is_raised_with_code() -> None:
    async def scenario(base: str) -> None:
        async with Client(base, "wrong") as client:
            with pytest.raises(APIError) as caught:
                await client.me()
        assert caught.value.status == 401 and caught.value.code == "unauthorized"

    run(scenario)


def test_gateway_ready_and_dm_events() -> None:
    async def scenario(base: str) -> None:
        async with Client(base, TOKEN) as client:
            async with client.gateway() as gateway:
                assert gateway.ready["session_id"] == "s1"
                await gateway.send_dm("c1", "  hi  ")
                await gateway.typing_start("c1")
                await gateway.set_presence("idle")
                seen = []
                async for event in gateway:
                    seen.append(event["d"])
                    if len(seen) == 3:
                        break
        assert seen[0] == {"op": "dm_send", "d": {"channel_id": "c1", "content": "hi"}}
        assert seen[1]["op"] == "typing_start"
        assert seen[2]["d"] == {"status": "idle"}

    run(scenario)


def test_gateway_rejects_bad_token() -> None:
    async def scenario(base: str) -> None:
        with pytest.raises(GatewayError):
            async with Gateway(base, "wrong"):
                pass

    run(scenario)


def test_input_validation_and_url_helpers() -> None:
    async def scenario(base: str) -> None:
        async with Gateway(base, TOKEN) as gateway:
            with pytest.raises(ValueError):
                await gateway.send_dm("c1", "   ")
            with pytest.raises(ValueError):
                await gateway.send_dm("c1", "x" * 4001)
            with pytest.raises(ValueError):
                await gateway.set_presence("busy")

    run(scenario)
    assert gateway_url(normalize_base_url("https://example.com/api/")) == "wss://example.com/api/v1/gateway"
    assert gateway_url("http://api.example.com") == "ws://api.example.com/v1/gateway"
    for bad in ("ftp://x", "example.com", "https://user:pw@example.com", "https://x.com/?a=1"):
        with pytest.raises(MountainError):
            normalize_base_url(bad)


def test_token_is_never_shown_and_gateway_needs_one() -> None:
    client = Client("https://example.com", TOKEN)
    assert TOKEN not in repr(client)
    with pytest.raises(MountainError):
        Client("https://example.com").gateway()


def test_resource_method_validation() -> None:
    async def scenario(base: str) -> None:
        async with Client(base, TOKEN) as client:
            with pytest.raises(ValueError):
                await client.user("")
            with pytest.raises(ValueError):
                await client.channel("")
            with pytest.raises(ValueError):
                await client.messages("c1", limit=101)
    run(scenario)
