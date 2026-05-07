"""Tests for the JSON-backed SessionStore."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from devin_telegram_bot.session_store import ChatSession, SessionStore


@pytest.fixture
def store_path(tmp_path: Path) -> Path:
    return tmp_path / "sessions.json"


async def test_set_and_get_round_trip(store_path: Path) -> None:
    store = SessionStore(store_path)
    await store.set(
        123,
        ChatSession(session_id="devin-1", devin_url="https://app.devin.ai/sessions/1"),
    )
    got = await store.get(123)
    assert got is not None
    assert got.session_id == "devin-1"
    assert got.devin_url == "https://app.devin.ai/sessions/1"
    assert got.has_active_session is True


async def test_persists_across_instances(store_path: Path) -> None:
    store = SessionStore(store_path)
    await store.set(7, ChatSession(session_id="devin-7", devin_url="u"))

    store2 = SessionStore(store_path)
    got = await store2.get(7)
    assert got is not None
    assert got.session_id == "devin-7"


async def test_update_changes_fields(store_path: Path) -> None:
    store = SessionStore(store_path)
    await store.set(7, ChatSession(session_id="devin-7", devin_url="u"))

    updated = await store.update(7, last_forwarded_event_id="e42")
    assert updated is not None
    assert updated.last_forwarded_event_id == "e42"

    got = await store.get(7)
    assert got is not None
    assert got.last_forwarded_event_id == "e42"


async def test_update_unknown_chat_returns_none(store_path: Path) -> None:
    store = SessionStore(store_path)
    assert await store.update(999, last_forwarded_event_id="x") is None


async def test_delete(store_path: Path) -> None:
    store = SessionStore(store_path)
    await store.set(7, ChatSession(session_id="devin-7", devin_url="u"))
    assert await store.delete(7) is True
    assert await store.delete(7) is False
    assert await store.get(7) is None


async def test_all_chats_returns_copy(store_path: Path) -> None:
    store = SessionStore(store_path)
    await store.set(1, ChatSession(session_id="a", devin_url=""))
    await store.set(2, ChatSession(session_id="b", devin_url=""))
    chats = await store.all_chats()
    assert set(chats.keys()) == {1, 2}
    chats[3] = ChatSession(session_id="c", devin_url="")
    again = await store.all_chats()
    assert set(again.keys()) == {1, 2}


async def test_upsert_creates_chat_when_missing(store_path: Path) -> None:
    store = SessionStore(store_path)
    state = await store.upsert(42, snapshot_id="snap-1", playbook_id="pb-2", max_acu_limit=5)
    assert state.snapshot_id == "snap-1"
    assert state.playbook_id == "pb-2"
    assert state.max_acu_limit == 5
    assert state.session_id is None
    assert state.has_active_session is False

    got = await store.get(42)
    assert got is not None
    assert got.snapshot_id == "snap-1"


async def test_upsert_updates_existing_chat_preserving_active_session(store_path: Path) -> None:
    store = SessionStore(store_path)
    await store.set(7, ChatSession(session_id="devin-7", devin_url="u"))
    await store.upsert(7, snapshot_id="snap-1")
    got = await store.get(7)
    assert got is not None
    assert got.session_id == "devin-7"
    assert got.snapshot_id == "snap-1"


async def test_clear_active_session_keeps_preferences(store_path: Path) -> None:
    store = SessionStore(store_path)
    await store.set(
        9,
        ChatSession(
            session_id="devin-9",
            devin_url="u",
            forwarded_event_ids=["a", "b"],
            last_forwarded_event_id="b",
            snapshot_id="snap-9",
            playbook_id="pb-9",
            max_acu_limit=3,
        ),
    )
    cleared = await store.clear_active_session(9)
    assert cleared is True

    got = await store.get(9)
    assert got is not None
    assert got.session_id is None
    assert got.devin_url is None
    assert got.last_forwarded_event_id is None
    assert got.forwarded_event_ids == []
    # Preferences must survive a reset.
    assert got.snapshot_id == "snap-9"
    assert got.playbook_id == "pb-9"
    assert got.max_acu_limit == 3
    assert got.has_active_session is False


async def test_clear_active_session_returns_false_when_nothing_to_clear(store_path: Path) -> None:
    store = SessionStore(store_path)
    assert await store.clear_active_session(9) is False
    await store.upsert(9, snapshot_id="snap-9")
    # Preferences only — no active session, so still nothing to clear.
    assert await store.clear_active_session(9) is False


async def test_loads_legacy_on_disk_schema(store_path: Path) -> None:
    """Old `sessions.json` files (PR #1 / PR #2 schema) must keep loading."""
    legacy = {
        "100": {
            "session_id": "devin-100",
            "devin_url": "https://app.devin.ai/sessions/100",
            "last_forwarded_event_id": "e1",
            "forwarded_event_ids": ["e1"],
        }
    }
    store_path.write_text(json.dumps(legacy), encoding="utf-8")  # noqa: ASYNC240

    store = SessionStore(store_path)
    got = await store.get(100)
    assert got is not None
    assert got.session_id == "devin-100"
    assert got.snapshot_id is None
    assert got.playbook_id is None
    assert got.max_acu_limit is None
