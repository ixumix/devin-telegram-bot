"""Tests for the DevinPoller message-selection logic."""

from __future__ import annotations

from devin_telegram_bot.devin_client import SessionMessage
from devin_telegram_bot.poller import DevinPoller
from devin_telegram_bot.session_store import ChatSession


def _msg(event_id: str, type_: str = "devin_message") -> SessionMessage:
    return SessionMessage(
        event_id=event_id,
        type=type_,
        message=f"text {event_id}",
        timestamp="2026-01-01T00:00:00Z",
    )


def test_select_new_skips_already_forwarded() -> None:
    state = ChatSession(
        session_id="s",
        devin_url="",
        forwarded_event_ids=["e1", "e2"],
    )
    messages = [_msg("e1"), _msg("e2"), _msg("e3")]

    new = DevinPoller._select_new_messages(messages, state)

    assert [m.event_id for m in new] == ["e3"]


def test_select_new_filters_non_forwardable_types() -> None:
    state = ChatSession(session_id="s", devin_url="")
    messages = [
        _msg("e1", type_="user_message"),
        _msg("e2", type_="devin_message"),
        _msg("e3", type_="system"),
    ]

    new = DevinPoller._select_new_messages(messages, state)

    assert [m.event_id for m in new] == ["e2"]
