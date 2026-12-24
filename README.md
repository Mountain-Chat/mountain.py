# mountain.py

The official synchronous Python SDK for [Mountain](https://mountain.rustdactyl.tech).

## Install

```sh
pip install mountain.py
```

The SDK reads `MOUNTAIN_BOT_TOKEN` from your exported environment or a local `.env`
file automatically using python-dotenv. You can also pass the token directly.

Create a `.env` file (keep it out of version control):

```dotenv
MOUNTAIN_BOT_TOKEN=mtc_your_bot_token
```

## Quick start

```python
from mountain import Bot

bot = Bot()  # reads MOUNTAIN_BOT_TOKEN automatically

print(bot.me())
print(bot.channels())

with bot.gateway() as gateway:
    gateway.send_message("GROUP_CHANNEL_ID", "Hello in a group!")
    for event in gateway:
        print(event["op"], event.get("d"))
```

Or pass a token explicitly:

```python
bot = Bot("mtc_your_bot_token")
# Optional: use a test/self-hosted Mountain server.
bot = Bot("mtc_your_bot_token", base_url="https://chat.example.com/api")
```

The default API address is `https://mountain.rustdactyl.tech`. No URL configuration
is required for the official Mountain service.

## API helpers

- `bot.discover()`, `bot.health()`, `bot.me()`
- `bot.user(user_id)` (a bot token may read only its own profile)
- `bot.bot_profile()` returns the bot ID, owner ID, name, username, display name, server count, and user-install count.
- `bot.channels()`, `bot.channel(channel_id)`, `bot.messages(channel_id, limit=50)
## Gateway messages

```python
with bot.gateway() as gateway:
    gateway.send_message("CHANNEL_ID", "This is public to the DM participants.")
    gateway.send_message("CHANNEL_ID", "Only the recipient sees this.", ephemeral=True)
```

Ephemeral messages are delivered only to the other DM participant and are not stored in
message history. Events include `expires_at`; recipient clients should remove the message
when it expires (15 minutes after delivery). Uploaded attachments are not currently supported.

Messages beginning with the configured command prefix are emitted as `command_message`
events, with parsed `command.name`, `command.arguments`, and `command.prefix` fields.
The default prefix is `/`; bots can change it with `command_prefix("!")`. The bot must
have the appropriate user installation or server installation and channel permissions.

Use `gateway.send_message(...)` for group conversations and `gateway.send_dm(...)` for one-to-one DMs (including bot DMs). Gateway events are ordinary dictionaries. `for event in gateway` blocks until events arrive.
The SDK handles gateway heartbeats in a background thread. No asyncio, aiohttp, or async
context managers are required.

## Errors

Errors derive from `MountainError`: `APIError` exposes `status`, `code`, and `message`;
`GatewayError` describes connection and event transport failures.

## Development

```sh
pip install -e ".[test]"
pytest
```

## License

MIT
