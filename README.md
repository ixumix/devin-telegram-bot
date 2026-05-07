# devin-telegram-bot

A small Telegram bot that turns a Telegram chat into a frontend for [Devin](https://devin.ai).

Each Telegram chat gets its own Devin session. The bot:

- creates a new Devin session on the first message in a chat (or on `/new`);
- forwards every subsequent text message into that same session via the Devin API;
- polls the Devin session in the background and forwards Devin's replies back into the Telegram chat.

> Heads-up: every Devin session consumes ACUs. Treat this bot as a personal/team tool and gate it with `ALLOWED_TELEGRAM_USER_IDS` — don't expose it to the public.

## Architecture

```
Telegram user
     │  text / commands
     ▼
[aiogram Dispatcher]  ── /new, /status, /reset, /help
     │
     │  POST /v1/sessions          (first message or /new)
     │  POST /v1/sessions/{id}/message  (subsequent messages)
     ▼
[Devin API]
     ▲
     │  GET /v1/sessions/{id}      (background poller every N seconds)
     │
[DevinPoller] ── filter `type == "devin_message"` ── send to Telegram chat
```

State (`chat_id -> session_id` and the set of already-forwarded `event_id`s) is persisted to a JSON file so the bot survives restarts without re-sending old messages.

## Requirements

- Python 3.11+
- A Telegram bot token from [@BotFather](https://t.me/BotFather)
- A Devin API key (Personal `apk_user_*` or Service `apk_*`) from <https://app.devin.ai/settings/api-keys>

## Quick start

```bash
git clone https://github.com/ixumix/devin-telegram-bot.git
cd devin-telegram-bot

python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

cp .env.example .env
# edit .env and fill in TELEGRAM_BOT_TOKEN and DEVIN_API_KEY

devin-telegram-bot
# or: python -m devin_telegram_bot
```

Open a chat with your bot in Telegram and send any message. The bot will create a Devin session, reply with the session URL, and start forwarding Devin's responses back into the chat as soon as they appear.

## Configuration

All configuration is read from environment variables (a local `.env` file is loaded automatically). See [`.env.example`](./.env.example) for the full list — the most important ones are:

| Variable | Required | Default | Notes |
|---|---|---|---|
| `TELEGRAM_BOT_TOKEN` | yes | – | From [@BotFather](https://t.me/BotFather). |
| `DEVIN_API_KEY` | yes | – | `apk_user_*` (personal) or `apk_*` (service). |
| `DEVIN_API_BASE_URL` | no | `https://api.devin.ai` | Override only on custom deployments. |
| `SESSION_STORE_PATH` | no | `sessions.json` | JSON file with chat→session state. |
| `POLL_INTERVAL_SECONDS` | no | `5` | How often the bot polls Devin for new messages. |
| `ALLOWED_TELEGRAM_USER_IDS` | no | empty (everyone) | Comma-separated Telegram user IDs allowed to use the bot. |
| `DEVIN_SESSION_TAG` | no | `telegram-bot` | Tag attached to every session created by the bot. |
| `TELEGRAM_PROXY_URL` | no | empty (direct) | Proxy used for Telegram traffic only. Supports `http`, `socks4`, `socks5`, `socks5h`. See [Running where Telegram is blocked](#running-where-telegram-is-blocked) below. |

To find your Telegram user ID, send `/start` to [@userinfobot](https://t.me/userinfobot) — copy the numeric `Id`.

## Bot commands

| Command | What it does |
|---|---|
| `/start`, `/menu` | Open the main menu (inline keyboard with **New chat**, **Settings**, **Status**, **Help**) |
| `/help` | Show the help text |
| `/new <prompt>` | Force-create a new Devin session for this chat (resets the existing one) |
| `/status` | Show the current Devin session ID and URL for this chat |
| `/settings` | Open the settings menu for this chat |
| `/reset` | Forget the active Devin session (per-chat settings are kept) |
| `/cancel` | Cancel the current settings input |

Any plain text message is either forwarded into the existing session or, if there is no session yet, used as the prompt for a brand-new one.

## Settings menu

Each chat has its own preferences that the bot applies whenever it creates a new Devin session for that chat. Open the menu with `/settings` (or via the **Settings** button) and use the inline keyboard to set:

- 📌 **Snapshot** — `snapshot_id` for the new session ([what is a snapshot](https://docs.devin.ai/api-reference/sessions/create-a-new-devin-session)).
- 📚 **Playbook** — `playbook_id` for the new session.
- ⚡ **ACU limit** — `max_acu_limit` to cap spend per session.
- 🤖 **Model** — informational only. Devin v1 API does not expose model selection — the underlying LLM (Claude) is managed by Devin. Use **Snapshot** / **Playbook** to switch behavior.
- 🔁 **Reset active session** — same as `/reset`. Clears the session pointer; preferences stay.

Settings are persisted in `sessions.json` (alongside session pointers) and survive restarts. They are applied to *new* sessions only — changing them does not retroactively rewrite an active session.

## Model selection — what's possible via the API

Devin's public API does not let you pick the language model directly. Internally Devin runs on Claude, and that's not a knob exposed to API consumers (today, at least). The Telegram bot reflects this honestly — the **🤖 Model** button explains the limitation and points you at Snapshot/Playbook, which are the supported way to customize how a session behaves at creation time.

## Devin API endpoints used

This bot only touches the public v1 API:

- `POST /v1/sessions` — [Create a new session](https://docs.devin.ai/api-reference/sessions/create-a-new-devin-session)
- `GET /v1/sessions/{session_id}` — [Retrieve session details and messages](https://docs.devin.ai/api-reference/sessions/retrieve-details-about-an-existing-session)
- `POST /v1/sessions/{session_id}/message` — [Send a message to an existing session](https://docs.devin.ai/api-reference/v1/sessions/send-a-message-to-an-existing-devin-session)

See the [API overview](https://docs.devin.ai/api-reference/overview) for the full list.

## Development

```bash
pip install -e ".[dev]"

ruff check .
mypy src
pytest -q
```

CI runs the same three checks on every push and pull request.

## Running where Telegram is blocked

In some regions (e.g. Russia, Iran) `api.telegram.org` is blocked at the network level and the bot will fail to start with a connection timeout from `aiohttp`. Two ways out:

1. **Run the bot on a VPS outside the blocked region.** The Devin API itself is not blocked, so as long as `api.telegram.org` is reachable from the host, no proxy is needed.
2. **Set `TELEGRAM_PROXY_URL`.** The bot will route *only* its Telegram traffic through that proxy; the connection to the Devin API stays direct. Supported schemes are `http`, `socks4`, `socks5`, and `socks5h` (the last is normalized to `socks5`, since SOCKS5 always resolves DNS through the proxy in `aiohttp_socks`). Example:

   ```bash
   TELEGRAM_PROXY_URL=socks5://user:pass@127.0.0.1:1080
   # or, with HTTP proxy:
   TELEGRAM_PROXY_URL=http://user:pass@proxy.example.com:8080
   ```

   Under the hood the proxy is wired in via [`aiohttp_socks.ProxyConnector`](https://github.com/romis2012/aiohttp-socks), which handles all five schemes uniformly.

## Limitations / known caveats

- **Polling, not webhooks.** Devin's v1 API does not expose webhooks publicly, so the bot polls every `POLL_INTERVAL_SECONDS`. Tune to taste; lower values mean snappier replies but more API calls.
- **Single process.** The JSON session store is not safe for multi-process use. Run exactly one instance.
- **Cost.** Every message that creates a new session burns ACUs. Always set `ALLOWED_TELEGRAM_USER_IDS` in any non-personal deployment.
- **Message types.** The poller only forwards messages with `type == "devin_message"`. Tool-call traces, status updates, and system messages are intentionally suppressed to keep the chat readable.

## License

[MIT](./LICENSE)
