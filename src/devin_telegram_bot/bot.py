"""Telegram bot wiring: handlers and lifecycle."""

from __future__ import annotations

import logging

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.base import BaseSession
from aiogram.filters import Command, CommandStart
from aiogram.types import BotCommand, Message

from .config import Config
from .devin_client import DevinAPIError, DevinClient
from .poller import DevinPoller
from .proxy_session import ProxyAiohttpSession
from .session_store import ChatSession, SessionStore

log = logging.getLogger(__name__)

START_TEXT = (
    "Привет! Я мост между Telegram и Devin.\n\n"
    "Команды:\n"
    "/new <prompt> — создать новую Devin-сессию для этого чата\n"
    "/status — показать текущую сессию\n"
    "/reset — забыть текущую сессию (новые сообщения создадут новую)\n"
    "/help — это сообщение\n\n"
    "Если сессия для чата уже есть, любое обычное сообщение будет переслано "
    "в неё. Если нет — будет создана новая сессия с этим текстом."
)


def _build_dispatcher(config: Config, devin: DevinClient, store: SessionStore) -> Dispatcher:
    dp = Dispatcher()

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

    @dp.message(CommandStart())
    async def _start(message: Message) -> None:
        if not await _is_allowed(message):
            return
        await message.answer(START_TEXT)

    @dp.message(Command("help"))
    async def _help(message: Message) -> None:
        if not await _is_allowed(message):
            return
        await message.answer(START_TEXT)

    @dp.message(Command("status"))
    async def _status(message: Message) -> None:
        if not await _is_allowed(message):
            return
        state = await store.get(message.chat.id)
        if state is None:
            await message.answer("В этом чате пока нет активной Devin-сессии. Напиши что-нибудь, чтобы начать.")
            return
        await message.answer(
            f"Текущая Devin-сессия: {state.session_id}\nURL: {state.devin_url}"
        )

    @dp.message(Command("reset"))
    async def _reset(message: Message) -> None:
        if not await _is_allowed(message):
            return
        deleted = await store.delete(message.chat.id)
        if deleted:
            await message.answer("Сессия для этого чата сброшена. Следующее сообщение создаст новую.")
        else:
            await message.answer("В этом чате и так не было активной сессии.")

    @dp.message(Command("new"))
    async def _new(message: Message) -> None:
        if not await _is_allowed(message):
            return
        prompt = _command_argument(message)
        if not prompt:
            await message.answer("Использование: /new <prompt>")
            return
        await store.delete(message.chat.id)
        await _create_session_and_reply(message, prompt, config, devin, store)

    @dp.message(F.text)
    async def _on_text(message: Message) -> None:
        if not await _is_allowed(message):
            return
        text = (message.text or "").strip()
        if not text:
            return

        state = await store.get(message.chat.id)
        if state is None:
            await _create_session_and_reply(message, text, config, devin, store)
            return

        try:
            result = await devin.send_message(state.session_id, text)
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


async def _create_session_and_reply(
    message: Message,
    prompt: str,
    config: Config,
    devin: DevinClient,
    store: SessionStore,
) -> None:
    tags = [config.devin_session_tag] if config.devin_session_tag else None
    title = _session_title_for_chat(message)
    try:
        result = await devin.create_session(prompt=prompt, title=title, tags=tags)
    except DevinAPIError as exc:
        log.exception("Failed to create Devin session")
        await message.answer(f"Не удалось создать сессию Devin: {exc}")
        return

    await store.set(
        message.chat.id,
        ChatSession(session_id=result.session_id, devin_url=result.url),
    )
    await message.answer(
        "Создана новая Devin-сессия.\n"
        f"ID: {result.session_id}\n"
        f"URL: {result.url}\n"
        "Жди ответа — он придёт сюда же."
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
        default=DefaultBotProperties(parse_mode=None),
        session=_build_telegram_session(config),
    )
    dp = _build_dispatcher(config, devin, store)

    poller = DevinPoller(bot, devin, store, interval_seconds=config.poll_interval_seconds)

    try:
        await bot.set_my_commands(
            [
                BotCommand(command="start", description="Знакомство с ботом"),
                BotCommand(command="new", description="Создать новую Devin-сессию"),
                BotCommand(command="status", description="Текущая сессия"),
                BotCommand(command="reset", description="Сбросить сессию"),
                BotCommand(command="help", description="Помощь"),
            ]
        )
        poller.start()
        await dp.start_polling(bot, handle_signals=True)
    finally:
        await poller.stop()
        await devin.aclose()
        await bot.session.close()
