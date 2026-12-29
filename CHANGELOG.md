# Changelog

## 0.8.0

- Add `Bot.fetch_commands()` to inspect the command definitions registered for the authenticated bot.
- Use the Discord-style `Authorization: Bot` scheme for bot REST requests.
- Report bounded runtime diagnostics to Mountain; secrets are redacted server-side.
- Add the legacy `prefix=` constructor alias alongside `command_prefix=`.
- Preserve the existing 0.7.0 client, gateway, and command APIs.
- Add optional Discord-style command option metadata while keeping existing command decorators compatible.
- Keep existing HTTP, gateway, and event APIs compatible.

## 0.7.1

- Add optional Discord-style command option metadata while keeping existing command decorators compatible.
- Preserve the 0.7.0 HTTP, gateway, and event APIs.


## 0.4.0

- Replace the asynchronous aiohttp client with a synchronous requests-based HTTP client.
- Add the beginner-friendly `Bot()` interface and keep `Client` as a compatibility alias.
- Load `MOUNTAIN_BOT_TOKEN` automatically from environment variables or `.env` using python-dotenv.
- Default to https://mountain.rustdactyl.tech while allowing custom server URLs.
- Use websocket-client for a synchronous gateway with automatic background heartbeats.
- Add recipient-only ephemeral messages and bot command-prefix helpers.
