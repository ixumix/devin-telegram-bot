"""Tests for the JSON-backed SessionStore."""

from __future__ import annotations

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
    # mutation of the returned dict should not affect store contents
    again = await store.all_chats()
    assert set(again.keys()) == {1, 2}
