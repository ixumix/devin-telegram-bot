"""Persistent mapping from Telegram chat IDs to Devin session state.

The store is intentionally simple — a JSON file on disk plus an in-memory cache,
guarded by an asyncio lock. It is *not* safe for multi-process use, but a single
bot process is the only intended consumer.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass
class ChatSession:
    """State we track per Telegram chat."""

    session_id: str
    devin_url: str
    last_forwarded_event_id: str | None = None
    forwarded_event_ids: list[str] = field(default_factory=list)


class SessionStore:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = asyncio.Lock()
        self._cache: dict[int, ChatSession] = {}
        self._loaded = False

    async def load(self) -> None:
        async with self._lock:
            self._load_locked()

    def _load_locked(self) -> None:
        if self._loaded:
            return
        if self._path.exists():
            raw = self._path.read_text(encoding="utf-8")
            data = json.loads(raw) if raw.strip() else {}
            for key, value in data.items():
                chat_id = int(key)
                self._cache[chat_id] = ChatSession(
                    session_id=str(value["session_id"]),
                    devin_url=str(value.get("devin_url", "")),
                    last_forwarded_event_id=value.get("last_forwarded_event_id"),
                    forwarded_event_ids=list(value.get("forwarded_event_ids", [])),
                )
        self._loaded = True

    def _save_locked(self) -> None:
        serializable = {str(chat_id): asdict(state) for chat_id, state in self._cache.items()}
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self._path.with_suffix(self._path.suffix + ".tmp")
        tmp_path.write_text(json.dumps(serializable, indent=2, sort_keys=True), encoding="utf-8")
        tmp_path.replace(self._path)

    async def get(self, chat_id: int) -> ChatSession | None:
        async with self._lock:
            self._load_locked()
            return self._cache.get(chat_id)

    async def set(self, chat_id: int, state: ChatSession) -> None:
        async with self._lock:
            self._load_locked()
            self._cache[chat_id] = state
            self._save_locked()

    async def update(self, chat_id: int, **changes: object) -> ChatSession | None:
        async with self._lock:
            self._load_locked()
            current = self._cache.get(chat_id)
            if current is None:
                return None
            for key, value in changes.items():
                if not hasattr(current, key):
                    raise AttributeError(f"ChatSession has no attribute {key!r}")
                setattr(current, key, value)
            self._save_locked()
            return current

    async def delete(self, chat_id: int) -> bool:
        async with self._lock:
            self._load_locked()
            if chat_id not in self._cache:
                return False
            del self._cache[chat_id]
            self._save_locked()
            return True

    async def all_chats(self) -> dict[int, ChatSession]:
        async with self._lock:
            self._load_locked()
            return dict(self._cache)
