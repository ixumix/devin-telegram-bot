"""Telegram bot wiring: handlers, inline UI, settings FSM, lifecycle."""

from __future__ import annotations

import logging

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.base import BaseSession
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand, CallbackQuery, Message

from . import ui
from .config import Config
from .devin_client import DevinAPIError, DevinClient
from .poller import DevinPoller
from .proxy_session import ProxyAiohttpSession
from .session_store import ChatSession, SessionStore

log = logging.getLogger(__name__)


class SettingsForm(StatesGroup):
    """FSM states for editing per-chat settings."""

    snapshot = State()
    playbook = State()
    acu = State()


_FIELD_BY_STATE: dict[State, str] = {
    SettingsForm.snapshot: "snapshot_id",
    SettingsForm.playbook: "playbook_id",
    SettingsForm.acu: "max_acu_limit",
}

_STATE_BY_KEY: dict[str, State] = {
    "snapshot": SettingsForm.snapshot,
    "playbook": SettingsForm.playbook,
    "acu": SettingsForm.acu,
}


def _build_dispatcher(config: Config, devin: DevinClient, store: SessionStore) -> Dispatcher:
    dp = Dispatcher(storage=MemoryStorage())

    async def _is_allowed(message: Message) -> bool:
        if message.from_user is None:
            return False
        if config.is_user_allowed(message.from_user.id):
            return True
        await message.answer(
            "Этот бот закрытый. Если ты должен иметь доступ — попроси владельца "
            "добавить твой Telegram user ID в ALLOWED_TELEGRAM_USER_IDS."
        )
        return False

    async def _is_allowed_cb(cb: CallbackQuery) -> bool:
        if cb.from_user is None:
            await cb.answer("Доступ запрещён", show_alert=True)
            return False
        if config.is_user_allowed(cb.from_user.id):
            return True
        await cb.answer("Этот бот закрытый.", show_alert=True)
        return False

    @dp.message(CommandStart())
    async def _start(message: Message, state: FSMContext) -> None:
        if not await _is_allowed(message):
            return
        await state.clear()
        await message.answer(ui.WELCOME_TEXT, reply_markup=ui.main_menu_keyboard())

    @dp.message(Command("menu"))
    async def _menu(message: Message, state: FSMContext) -> None:
        if not await _is_allowed(message):
            return
        await state.clear()
        await message.answer(ui.WELCOME_TEXT, reply_markup=ui.main_menu_keyboard())

    @dp.message(Command("help"))
    async def _help(message: Message) -> None:
        if not await _is_allowed(message):
            return
        await message.answer(ui.HELP_TEXT, reply_markup=ui.back_to_main_keyboard())

    @dp.message(Command("status"))
    async def _status(message: Message) -> None:
        if not await _is_allowed(message):
            return
        chat_state = await store.get(message.chat.id)
        await message.answer(
            ui.render_status(chat_state),
            reply_markup=ui.back_to_main_keyboard(),
            disable_web_page_preview=True,
        )

    @dp.message(Command("settings"))
    async def _settings(message: Message, state: FSMContext) -> None:
        if not await _is_allowed(message):
            return
        await state.clear()
        chat_state = await store.get(message.chat.id)
        await message.answer(
            ui.render_settings(chat_state),
            reply_markup=ui.settings_keyboard(),
        )

    @dp.message(Command("reset"))
    async def _reset(message: Message, state: FSMContext) -> None:
        if not await _is_allowed(message):
            return
        await state.clear()
        cleared = await store.clear_active_session(message.chat.id)
        if cleared:
            await message.answer(
                "🔁 Активная Devin-сессия сброшена. Настройки чата сохранены. "
                "Следующее сообщение создаст новую сессию.",
                reply_markup=ui.main_menu_keyboard(),
            )
        else:
            await message.answer(
                "В этом чате и так не было активной сессии.",
                reply_markup=ui.main_menu_keyboard(),
            )

    @dp.message(Command("cancel"))
    async def _cancel(message: Message, state: FSMContext) -> None:
        if not await _is_allowed(message):
            return
        current = await state.get_state()
        await state.clear()
        if current is None:
            await message.answer("Нечего отменять.")
            return
        chat_state = await store.get(message.chat.id)
        await message.answer(
            "Отменено.\n\n" + ui.render_settings(chat_state),
            reply_markup=ui.settings_keyboard(),
        )

    @dp.message(Command("new"))
    async def _new(message: Message, state: FSMContext) -> None:
        if not await _is_allowed(message):
            return
        await state.clear()
        prompt = _command_argument(message)
        if not prompt:
            await message.answer(
                "Использование: <code>/new ваш промпт</code>",
                reply_markup=ui.main_menu_keyboard(),
            )
            return
        await store.clear_active_session(message.chat.id)
        await _create_session_and_reply(message, prompt, config, devin, store)

    # ----- Callback handlers -----

    @dp.callback_query(F.data == "menu:main")
    async def _cb_main(cb: CallbackQuery, state: FSMContext) -> None:
        if not await _is_allowed_cb(cb):
            return
        await state.clear()
        await _safe_edit(cb, ui.WELCOME_TEXT, ui.main_menu_keyboard())
        await cb.answer()

    @dp.callback_query(F.data == "menu:help")
    async def _cb_help(cb: CallbackQuery) -> None:
        if not await _is_allowed_cb(cb):
            return
        await _safe_edit(cb, ui.HELP_TEXT, ui.back_to_main_keyboard())
        await cb.answer()

    @dp.callback_query(F.data == "menu:status")
    async def _cb_status(cb: CallbackQuery) -> None:
        if not await _is_allowed_cb(cb):
            return
        chat_state = await store.get(cb.message.chat.id) if cb.message else None
        await _safe_edit(cb, ui.render_status(chat_state), ui.back_to_main_keyboard())
        await cb.answer()

    @dp.callback_query(F.data == "menu:settings")
    async def _cb_settings(cb: CallbackQuery, state: FSMContext) -> None:
        if not await _is_allowed_cb(cb):
            return
        await state.clear()
        chat_state = await store.get(cb.message.chat.id) if cb.message else None
        await _safe_edit(cb, ui.render_settings(chat_state), ui.settings_keyboard())
        await cb.answer()

    @dp.callback_query(F.data == "menu:new")
    async def _cb_new(cb: CallbackQuery, state: FSMContext) -> None:
        if not await _is_allowed_cb(cb):
            return
        await state.clear()
        if cb.message is not None:
            await store.clear_active_session(cb.message.chat.id)
        await cb.answer("Старая сессия сброшена. Пришли первое сообщение — оно станет промптом.")

    @dp.callback_query(F.data == "settings:model")
    async def _cb_model(cb: CallbackQuery) -> None:
        if not await _is_allowed_cb(cb):
            return
        await _safe_edit(cb, ui.MODEL_INFO_TEXT, ui.model_info_keyboard())
        await cb.answer()

    @dp.callback_query(F.data == "settings:reset")
    async def _cb_reset(cb: CallbackQuery, state: FSMContext) -> None:
        if not await _is_allowed_cb(cb):
            return
        await state.clear()
        if cb.message is None:
            await cb.answer()
            return
        cleared = await store.clear_active_session(cb.message.chat.id)
        chat_state = await store.get(cb.message.chat.id)
        await _safe_edit(cb, ui.render_settings(chat_state), ui.settings_keyboard())
        await cb.answer(
            "🔁 Сессия сброшена" if cleared else "Активной сессии не было",
            show_alert=False,
        )

    @dp.callback_query(F.data.startswith("settings:edit:"))
    async def _cb_edit(cb: CallbackQuery, state: FSMContext) -> None:
        if not await _is_allowed_cb(cb):
            return
        if cb.data is None:
            return
        key = cb.data.removeprefix("settings:edit:")
        target_state = _STATE_BY_KEY.get(key)
        if target_state is None:
            await cb.answer("Неизвестный пункт настроек", show_alert=True)
            return
        await state.set_state(target_state)
        await _safe_edit(cb, ui.edit_prompt_text(key), ui.edit_prompt_keyboard())
        await cb.answer()

    @dp.callback_query(F.data == "settings:cancel")
    async def _cb_cancel(cb: CallbackQuery, state: FSMContext) -> None:
        if not await _is_allowed_cb(cb):
            return
        await state.clear()
        chat_state = await store.get(cb.message.chat.id) if cb.message else None
        await _safe_edit(cb, ui.render_settings(chat_state), ui.settings_keyboard())
        await cb.answer("Отменено")

    # ----- FSM input handlers (must come before the catch-all text handler) -----

    @dp.message(SettingsForm.snapshot, F.text)
    async def _save_snapshot(message: Message, state: FSMContext) -> None:
        await _save_setting_value(message, state, SettingsForm.snapshot, store)

    @dp.message(SettingsForm.playbook, F.text)
    async def _save_playbook(message: Message, state: FSMContext) -> None:
        await _save_setting_value(message, state, SettingsForm.playbook, store)

    @dp.message(SettingsForm.acu, F.text)
    async def _save_acu(message: Message, state: FSMContext) -> None:
        await _save_setting_value(message, state, SettingsForm.acu, store)

    @dp.message(F.text)
    async def _on_text(message: Message) -> None:
        if not await _is_allowed(message):
            return
        text = (message.text or "").strip()
        if not text:
            return

        chat_state = await store.get(message.chat.id)
        if chat_state is None or not chat_state.has_active_session:
            await _create_session_and_reply(message, text, config, devin, store)
            return
        assert chat_state.session_id is not None

        try:
            result = await devin.send_message(chat_state.session_id, text)
        except DevinAPIError as exc:
            log.exception("Failed to forward message to Devin")
            await message.answer(f"Не удалось отправить сообщение в Devin: {exc}")
            return

        if result and result.get("detail"):
            await message.answer(
                f"Devin не принял сообщение: {result['detail']}\n"
                "Можно сбросить сессию через /reset и начать заново."
            )

    return dp


async def _save_setting_value(
    message: Message,
    state: FSMContext,
    form_state: State,
    store: SessionStore,
) -> None:
    text = (message.text or "").strip()
    field_name = _FIELD_BY_STATE[form_state]

    if text == "/cancel":
        await state.clear()
        chat_state = await store.get(message.chat.id)
        await message.answer(
            "Отменено.\n\n" + ui.render_settings(chat_state),
            reply_markup=ui.settings_keyboard(),
        )
        return

    if text == "/clear" or text == "":
        await store.upsert(message.chat.id, **{field_name: None})
        await state.clear()
        chat_state = await store.get(message.chat.id)
        await message.answer(
            f"✅ Поле очищено.\n\n{ui.render_settings(chat_state)}",
            reply_markup=ui.settings_keyboard(),
        )
        return

    if form_state is SettingsForm.acu:
        try:
            value: object = int(text)
        except ValueError:
            await message.answer(
                "Это должно быть целое число. Попробуй ещё раз или /cancel.",
                reply_markup=ui.edit_prompt_keyboard(),
            )
            return
        if not isinstance(value, int) or value <= 0:
            await message.answer(
                "Лимит ACU должен быть положительным числом. Попробуй ещё раз или /cancel.",
                reply_markup=ui.edit_prompt_keyboard(),
            )
            return
    else:
        value = text

    await store.upsert(message.chat.id, **{field_name: value})
    await state.clear()
    chat_state = await store.get(message.chat.id)
    await message.answer(
        f"✅ Сохранено.\n\n{ui.render_settings(chat_state)}",
        reply_markup=ui.settings_keyboard(),
    )


async def _safe_edit(
    cb: CallbackQuery,
    text: str,
    reply_markup: object,
) -> None:
    """Edit the message that owns the callback, or send a new one if editing fails."""
    msg = cb.message
    if not isinstance(msg, Message):
        return
    try:
        await msg.edit_text(text, reply_markup=reply_markup)  # type: ignore[arg-type]
    except Exception:
        try:
            await msg.answer(text, reply_markup=reply_markup)  # type: ignore[arg-type]
        except Exception:
            log.exception("Failed to refresh message after callback")


async def _create_session_and_reply(
    message: Message,
    prompt: str,
    config: Config,
    devin: DevinClient,
    store: SessionStore,
) -> None:
    chat_state = await store.get(message.chat.id) or ChatSession()
    tags = [config.devin_session_tag] if config.devin_session_tag else None
    title = _session_title_for_chat(message)
    try:
        result = await devin.create_session(
            prompt=prompt,
            title=title,
            tags=tags,
            snapshot_id=chat_state.snapshot_id,
            playbook_id=chat_state.playbook_id,
            max_acu_limit=chat_state.max_acu_limit,
        )
    except DevinAPIError as exc:
        log.exception("Failed to create Devin session")
        await message.answer(f"Не удалось создать сессию Devin: {exc}")
        return

    await store.upsert(
        message.chat.id,
        session_id=result.session_id,
        devin_url=result.url,
        last_forwarded_event_id=None,
        forwarded_event_ids=[],
    )
    await message.answer(
        "✨ Создана новая Devin-сессия.\n\n"
        f"🆔 <code>{result.session_id}</code>\n"
        f"🔗 {result.url}\n\n"
        "Жди ответа — он придёт сюда же.",
        reply_markup=ui.main_menu_keyboard(),
        disable_web_page_preview=True,
    )


def _command_argument(message: Message) -> str:
    """Return the text after a `/command ` prefix, or empty string."""
    text = message.text or ""
    parts = text.split(maxsplit=1)
    return parts[1].strip() if len(parts) > 1 else ""


def _session_title_for_chat(message: Message) -> str:
    chat = message.chat
    if chat.title:
        return f"Telegram: {chat.title}"
    user = message.from_user
    if user is not None:
        if user.username:
            return f"Telegram: @{user.username}"
        if user.full_name:
            return f"Telegram: {user.full_name}"
    return f"Telegram chat {chat.id}"


def _build_telegram_session(config: Config) -> BaseSession | None:
    """Return the aiogram session to use for Telegram traffic.

    Returns ``None`` to let aiogram pick its default direct-connection session,
    or a ``ProxyAiohttpSession`` if ``TELEGRAM_PROXY_URL`` is configured.
    """
    if not config.telegram_proxy_url:
        return None
    log.info("Routing Telegram traffic through proxy %s", config.telegram_proxy_url)
    return ProxyAiohttpSession(config.telegram_proxy_url)


async def run_bot(config: Config) -> None:
    """Start the bot, the poller, and run forever."""
    store = SessionStore(config.session_store_path)
    await store.load()

    devin = DevinClient(api_key=config.devin_api_key, base_url=config.devin_api_base_url)
    bot = Bot(
        token=config.telegram_bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
        session=_build_telegram_session(config),
    )
    dp = _build_dispatcher(config, devin, store)

    poller = DevinPoller(bot, devin, store, interval_seconds=config.poll_interval_seconds)

    try:
        await bot.set_my_commands(
            [
                BotCommand(command="start", description="Главное меню"),
                BotCommand(command="menu", description="Главное меню"),
                BotCommand(command="settings", description="Настройки чата"),
                BotCommand(command="status", description="Текущая сессия"),
                BotCommand(command="new", description="Новая Devin-сессия"),
                BotCommand(command="reset", description="Сбросить активную сессию"),
                BotCommand(command="help", description="Помощь"),
            ]
        )
        poller.start()
        await dp.start_polling(bot, handle_signals=True)
    finally:
        await poller.stop()
        await devin.aclose()
        await bot.session.close()
