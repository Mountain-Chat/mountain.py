# Changelog

## 0.4.0

- Replace the asynchronous aiohttp client with a synchronous standard-library HTTP client.
- Add the beginner-friendly `Bot()` interface and keep `Client` as a compatibility alias.
- Load `MOUNTAIN_BOT_TOKEN` automatically from environment variables or `.env` using python-dotenv.
- Default to https://mountain.rustdactyl.tech while allowing custom server URLs.
- Use websocket-client for a synchronous gateway with automatic background heartbeats.
- Add recipient-only ephemeral messages and bot command-prefix helpers.
