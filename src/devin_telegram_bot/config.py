"""Configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class Config:
    telegram_bot_token: str
    devin_api_key: str
    devin_api_base_url: str
    session_store_path: Path
    poll_interval_seconds: float
    allowed_telegram_user_ids: frozenset[int] = field(default_factory=frozenset)
    devin_session_tag: str | None = None

    @property
    def allow_all_users(self) -> bool:
        return not self.allowed_telegram_user_ids

    def is_user_allowed(self, user_id: int) -> bool:
        return self.allow_all_users or user_id in self.allowed_telegram_user_ids


def _parse_user_ids(raw: str | None) -> frozenset[int]:
    if not raw:
        return frozenset()
    ids: set[int] = set()
    for chunk in raw.split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        try:
            ids.add(int(chunk))
        except ValueError as exc:
            raise ValueError(
                f"ALLOWED_TELEGRAM_USER_IDS contains a non-integer entry: {chunk!r}"
            ) from exc
    return frozenset(ids)


def load_config(env_file: str | os.PathLike[str] | None = ".env") -> Config:
    """Load configuration from environment variables (and an optional .env file).

    Required:
        TELEGRAM_BOT_TOKEN
        DEVIN_API_KEY

    Optional (with defaults):
        DEVIN_API_BASE_URL=https://api.devin.ai
        SESSION_STORE_PATH=sessions.json
        POLL_INTERVAL_SECONDS=5
        ALLOWED_TELEGRAM_USER_IDS=  (comma-separated; empty means allow everyone)
        DEVIN_SESSION_TAG=telegram-bot
    """
    if env_file is not None:
        load_dotenv(env_file, override=False)

    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not set")

    devin_key = os.environ.get("DEVIN_API_KEY", "").strip()
    if not devin_key:
        raise RuntimeError("DEVIN_API_KEY is not set")

    base_url = os.environ.get("DEVIN_API_BASE_URL", "https://api.devin.ai").rstrip("/")
    store_path = Path(os.environ.get("SESSION_STORE_PATH", "sessions.json"))
    poll_interval = float(os.environ.get("POLL_INTERVAL_SECONDS", "5"))
    if poll_interval <= 0:
        raise ValueError("POLL_INTERVAL_SECONDS must be positive")

    allowed = _parse_user_ids(os.environ.get("ALLOWED_TELEGRAM_USER_IDS"))
    tag = os.environ.get("DEVIN_SESSION_TAG", "telegram-bot").strip() or None

    return Config(
        telegram_bot_token=token,
        devin_api_key=devin_key,
        devin_api_base_url=base_url,
        session_store_path=store_path,
        poll_interval_seconds=poll_interval,
        allowed_telegram_user_ids=allowed,
        devin_session_tag=tag,
    )
