"""Persistent mapping from Telegram chat IDs to Devin session state.

The store holds two kinds of data per chat:

* the active Devin session (``session_id``, ``devin_url``, list of forwarded
  ``event_id``s) — may be absent if the chat has never started a session yet
  or has just been reset;
* per-chat preferences (``snapshot_id``, ``playbook_id``, ``max_acu_limit``)
  that are applied whenever a new Devin session is created.

The store is intentionally simple — a JSON file on disk plus an in-memory
cache, guarded by an asyncio lock. It is *not* safe for multi-process use,
but a single bot process is the only intended consumer.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass
class ChatSession:
    """Per-chat state: preferences + optional active Devin session."""

    session_id: str | None = None
    devin_url: str | None = None
    last_forwarded_event_id: str | None = None
    forwarded_event_ids: list[str] = field(default_factory=list)
    snapshot_id: str | None = None
    playbook_id: str | None = None
    max_acu_limit: int | None = None

    @property
    def has_active_session(self) -> bool:
        return self.session_id is not None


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
                self._cache[chat_id] = _chat_session_from_raw(value)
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
            _apply_changes(current, changes)
            self._save_locked()
            return current

    async def upsert(self, chat_id: int, **changes: object) -> ChatSession:
        """Get-or-create the chat row, apply field changes, persist, return it."""
        async with self._lock:
            self._load_locked()
            current = self._cache.get(chat_id)
            if current is None:
                current = ChatSession()
                self._cache[chat_id] = current
            _apply_changes(current, changes)
            self._save_locked()
            return current

    async def clear_active_session(self, chat_id: int) -> bool:
        """Clear active session fields but keep the chat's preferences.

        Returns True if there was an active session to clear.
        """
        async with self._lock:
            self._load_locked()
            current = self._cache.get(chat_id)
            if current is None or current.session_id is None:
                return False
            current.session_id = None
            current.devin_url = None
            current.last_forwarded_event_id = None
            current.forwarded_event_ids = []
            self._save_locked()
            return True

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


def _chat_session_from_raw(value: dict[str, object]) -> ChatSession:
    """Build a ChatSession from raw JSON data, tolerating older on-disk schemas."""
    session_id = value.get("session_id")
    devin_url = value.get("devin_url")
    max_acu_raw = value.get("max_acu_limit")
    raw_event_ids = value.get("forwarded_event_ids") or []
    event_ids = [str(item) for item in raw_event_ids] if isinstance(raw_event_ids, list) else []
    return ChatSession(
        session_id=str(session_id) if session_id else None,
        devin_url=str(devin_url) if devin_url else None,
        last_forwarded_event_id=_optional_str(value.get("last_forwarded_event_id")),
        forwarded_event_ids=event_ids,
        snapshot_id=_optional_str(value.get("snapshot_id")),
        playbook_id=_optional_str(value.get("playbook_id")),
        max_acu_limit=int(max_acu_raw) if isinstance(max_acu_raw, int | float) else None,
    )


def _optional_str(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _apply_changes(state: ChatSession, changes: dict[str, object]) -> None:
    for key, value in changes.items():
        if not hasattr(state, key):
            raise AttributeError(f"ChatSession has no attribute {key!r}")
        setattr(state, key, value)
