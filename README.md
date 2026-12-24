# mountain.py

The official Python bot SDK for [Mountain](https://mountain.rustdactyl.tech). Its
bot lifecycle and event model follow the familiar discord.py style, with a small
decorator-based command API.

## Install

```sh
pip install mountain.py
```

Put your bot token in a `.env` file (do not commit it). Bot API calls authenticate with `Authorization: Bot <token>`; the user `Bearer` scheme is not used for bot credentials:

```dotenv
MOUNTAIN_BOT_TOKEN=mtc_your_bot_token
```

## Quick start

```python
from mountain import Bot, Intents

bot = Bot(prefix="/", intents=Intents.default())

@bot.event
def on_ready():
    print(f"Logged in as {bot.user['name']}")

@bot.command("ping", "Check whether the bot is online")
def ping(msg):
    msg.reply("Pong!")

bot.run()
```

For an existing asyncio application, use `await bot.start()` and later
`await bot.close()`. `bot.run()` owns the event loop for ordinary scripts.

## Events and commands

Yapper-style synchronous commands and event decorators are supported:

```python
@bot.command("ping", "Check whether the bot is online")
def ping(msg):
    msg.reply("Pong!")

@bot.on("message")
def audit(msg):
    print(msg.author_id, msg.args, msg.argv)
```

For async commands, `msg.reply("...")` safely schedules the reply on the bot event loop; `await msg.send("...")` is also available when you prefer explicit awaiting.

- `@bot.event` registers a named `on_<event>` handler.
- `@bot.listen("message")` registers an additional listener.
- `@bot.command("name", "description")` registers a prefix command and publishes its name and description to Mountain when the bot starts.
- Both synchronous and asynchronous callbacks are supported.
- Callback exceptions are logged locally and sent to the bot's private runtime log in the developer portal; they do not terminate the gateway worker or prevent other listeners from running.

The `Context` passed to a command exposes `ctx.message`, `ctx.author_id`,
`ctx.channel_id`, `await ctx.send("...")`, and `ctx.reply("...")`.
For synchronous Yapper-style callbacks, `ctx.reply()` schedules the reply and
returns a Future. Replies preserve the referenced message, so the chat shows who
the bot is replying to.

## REST resources

Use async resource methods:

- `await bot.fetch_current_user()`
- `await bot.fetch_channels()`
- `await bot.fetch_channel(channel_id)`
- `await bot.fetch_messages(channel_id, limit=50)`
- `await bot.send_message(channel_id, "Hello")`

Bot current-user data is deliberately limited to the bot's ID, username, display
name, owner ID, application name, and installation counts. It does not grant
general access to human user profiles.

## Gateway

The SDK uses the Discord-style gateway envelope: Hello, Identify, Dispatch,
Heartbeat, and Heartbeat ACK opcodes. The SDK manages heartbeats and reconnects
with backoff. Message creation uses the REST API; gateway events are for realtime
updates. Configure event groups with `Intents.default()` or `Intents.all()`.

Callbacks may be synchronous or asynchronous. Their exceptions are isolated and logged; transient API login failures and gateway disconnects are retried with backoff.

## Errors and development

API errors expose `status`, `code`, and `message`. Gateway and callback errors
are logged; transient gateway disconnects are retried automatically.

```sh
pip install -e ".[test]"
pytest
```

## License

MIT

### Bot presence

While the bot is connected, update its visible presence with:

```python
await bot.change_presence("idle")  # online, idle, dnd, or invisible
```
