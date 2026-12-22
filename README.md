# mountain.py

The official Python SDK for [Mountain](https://github.com/Mountain-Chat). It talks to
Mountain's public HTTP API and WebSocket gateway.

> **Early release.** Mountain's API is still being built, so this library covers only what
> the API offers today: discovery, health, token identity, and the gateway (heartbeat,
> direct messages, typing and presence). It will grow with the API.

## Installation

```sh
pip install mountain.py
```

Requires Python 3.12 or newer. The import name is `mountain`.

## Usage

Pass the API address you use (`https://api.<domain>` or `https://<domain>/api`) and a bearer token.

```python
import asyncio
from mountain import Client

async def main() -> None:
    async with Client("https://api.example.com", "YOUR_TOKEN") as client:
        print(await client.discover())
        print(await client.me())          # {"id": ..., "type": "user" | "bot", "scopes": [...]}

        async with client.gateway() as gateway:
            await gateway.set_presence("online")
            async for event in gateway:   # heartbeats are sent for you
                print(event["op"], event.get("d"))

asyncio.run(main())
```

Gateway helpers: `send_dm(channel_id, content)`, `typing_start`, `typing_stop`,
`set_presence(status)` (`online`, `idle`, `dnd`, `invisible`) and `send(op, data)` for raw events.
Events are plain dictionaries with `op` and `d` keys.

Errors derive from `MountainError`: `APIError` (has `status`, `code`, `message`) and `GatewayError`.

Keep tokens out of source code and logs; the library never prints them.

## Development

```sh
pip install -e ".[test]"
pytest
```

## License

MIT
