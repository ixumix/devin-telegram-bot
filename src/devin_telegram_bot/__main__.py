"""CLI entry point: ``python -m devin_telegram_bot`` or ``devin-telegram-bot``."""

from __future__ import annotations

import asyncio
import logging
import sys

from .bot import run_bot
from .config import load_config


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)

    if argv and argv[0] in {"-h", "--help"}:
        print(_HELP_TEXT)
        return 0
    if argv and argv[0] in {"-V", "--version"}:
        from . import __version__

        print(__version__)
        return 0

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    )
    logging.getLogger("aiogram").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)

    try:
        config = load_config()
    except (RuntimeError, ValueError) as exc:
        print(f"configuration error: {exc}", file=sys.stderr)
        return 2

    try:
        asyncio.run(run_bot(config))
    except KeyboardInterrupt:
        return 0
    return 0


_HELP_TEXT = """Usage: devin-telegram-bot

Reads configuration from environment variables (and a local .env file if
present). See .env.example in the repo for the full list.

Required:
  TELEGRAM_BOT_TOKEN   Telegram bot token from @BotFather
  DEVIN_API_KEY        Devin Personal/Service API key (apk_user_* or apk_*)

Run with `--help` to see this message or `--version` to print the version.
"""


if __name__ == "__main__":
    raise SystemExit(main())
