"""Tests for the inline-keyboard UI helpers."""

from __future__ import annotations

import pytest

from devin_telegram_bot import ui
from devin_telegram_bot.session_store import ChatSession


def _all_callback_data(markup: object) -> list[str]:
    inline = getattr(markup, "inline_keyboard", [])
    return [btn.callback_data for row in inline for btn in row if btn.callback_data is not None]


def test_main_menu_keyboard_has_expected_buttons() -> None:
    kb = ui.main_menu_keyboard()
    callbacks = _all_callback_data(kb)
    assert "menu:new" in callbacks
    assert "menu:settings" in callbacks
    assert "menu:status" in callbacks
    assert "menu:help" in callbacks


def test_settings_keyboard_exposes_each_field_and_model_button() -> None:
    kb = ui.settings_keyboard()
    callbacks = _all_callback_data(kb)
    assert "settings:edit:snapshot" in callbacks
    assert "settings:edit:playbook" in callbacks
    assert "settings:edit:acu" in callbacks
    assert "settings:model" in callbacks
    assert "settings:reset" in callbacks
    assert "menu:main" in callbacks


def test_render_settings_marks_fields_as_unset_when_state_is_empty() -> None:
    text = ui.render_settings(None)
    assert "Snapshot" in text
    assert "Playbook" in text
    assert "Лимит ACU" in text
    assert "не задан" in text


def test_render_settings_shows_current_values() -> None:
    state = ChatSession(snapshot_id="snap-1", playbook_id="pb-2", max_acu_limit=10)
    text = ui.render_settings(state)
    assert "snap-1" in text
    assert "pb-2" in text
    assert "10" in text


def test_render_status_for_empty_chat_explains_no_session() -> None:
    text = ui.render_status(None)
    assert "нет активной" in text


def test_render_status_for_active_session_shows_id_and_url() -> None:
    state = ChatSession(
        session_id="devin-1",
        devin_url="https://app.devin.ai/sessions/1",
        snapshot_id="snap-1",
    )
    text = ui.render_status(state)
    assert "devin-1" in text
    assert "https://app.devin.ai/sessions/1" in text
    assert "snap-1" in text


def test_model_info_text_is_honest_about_api_limits() -> None:
    assert "не позволяет выбирать языковую модель" in ui.MODEL_INFO_TEXT


@pytest.mark.parametrize("field_name", ["snapshot", "playbook", "acu"])
def test_edit_prompt_text_mentions_clear_and_cancel(field_name: str) -> None:
    text = ui.edit_prompt_text(field_name)
    assert "/clear" in text
    assert "/cancel" in text


def test_edit_prompt_text_unknown_field_raises() -> None:
    with pytest.raises(KeyError):
        ui.edit_prompt_text("nope")
