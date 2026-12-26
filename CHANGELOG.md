# Changelog

## 0.8.0

- Complete bot command registration and retrieval against the versioned API.
- Use the Discord-style `Authorization: Bot` scheme for bot REST requests.
- Report bounded runtime diagnostics to Mountain; secrets are redacted server-side.
- Keep the existing gateway v2 handshake and all 0.7.0 public APIs compatible.


## 0.4.0

- Replace the asynchronous aiohttp client with a synchronous requests-based HTTP client.
- Add the beginner-friendly `Bot()` interface and keep `Client` as a compatibility alias.
- Load `MOUNTAIN_BOT_TOKEN` automatically from environment variables or `.env` using python-dotenv.
- Default to https://mountain.rustdactyl.tech while allowing custom server URLs.
- Use websocket-client for a synchronous gateway with automatic background heartbeats.
- Add recipient-only ephemeral messages and bot command-prefix helpers.
