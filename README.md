# mountain.py

The official Python SDK for [Mountain](https://mountain.rustdactyl.tech). It includes the bot gateway client and a server-side OAuth2 client for third-party applications.

## Install

```sh
pip install mountain.py
```

## User OAuth2 (Login with Mountain)

Register an OAuth2 redirect URL in the Developer Portal and keep your client secret on your server. Mountain uses the authorization-code flow with S256 PKCE. The current user scope is `identify`.

```python
from mountain import OAuth2Client
import secrets

oauth = OAuth2Client("YOUR_CLIENT_ID", "YOUR_CLIENT_SECRET")

# Save this verifier in the user's server-side session alongside state.
state = secrets.token_urlsafe(32)
url, verifier = oauth.authorization_url(
    "https://example.com/auth/mountain/callback",
    state=state,
    scopes=("identify",),
)
# Redirect the browser to url.

# In your callback, validate state against the session before exchanging code.
tokens = oauth.exchange_code(
    request.args["code"],
    "https://example.com/auth/mountain/callback",
    code_verifier=verifier,
)
user = oauth.fetch_current_user(tokens["access_token"])

# Later, rotate the refresh token and store the returned replacement pair.
tokens = oauth.refresh(tokens["refresh_token"])

# Disconnect the application and invalidate the token pair.
oauth.revoke(tokens["access_token"])
```

The SDK returns `(authorization_url, code_verifier)` from `authorization_url()`. Store both the state and verifier server-side; never trust a callback without checking the returned state. Access tokens expire after one hour and refresh tokens rotate when used. The client secret and tokens must never be shipped to browser JavaScript or committed to source control.

## Bot quick start

Bot credentials use the `Bot` authorization scheme and are separate from user OAuth Bearer tokens.

```python
from mountain import Bot, Intents

bot = Bot(prefix="/", intents=Intents.default())

@bot.event
def on_ready():
    print(f"Logged in as {bot.user['name']}")

@bot.command("ping", "Check whether the bot is online")
def ping(ctx):
    ctx.reply("Pong!")

bot.run()
```

For an existing asyncio application, use `await bot.start()` and later `await bot.close()`.

## REST resources

Bot methods include `await bot.fetch_current_user()`, `await bot.fetch_channels()`, `await bot.fetch_channel(channel_id)`, `await bot.fetch_messages(channel_id)`, and `await bot.send_message(channel_id, "Hello")`. Use `bot.fetch_commands()` to inspect the command catalog synchronized by `@bot.command`. Bot REST requests use `Authorization: Bot <token>`; the gateway sends the same token in its Identify payload over the WebSocket.

## License

MIT

### Bot presence

While the bot is connected, update its visible presence with:

```python
await bot.change_presence("idle")  # online, idle, dnd, or invisible
```
