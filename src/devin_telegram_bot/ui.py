"""Inline keyboards and rendered text blocks for the bot's UX."""

from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from .session_store import ChatSession

NOT_SET = "<i>не задан</i>"

WELCOME_TEXT = (
    "👋 <b>Привет!</b> Я мост между Telegram и Devin.\n\n"
    "Просто пиши мне сообщения — я отправлю их в Devin и пришлю ответы сюда. "
    "Каждый Telegram-чат держит свою отдельную сессию Devin.\n\n"
    "Через кнопки ниже можно посмотреть статус, открыть настройки чата "
    "или принудительно начать новую сессию."
)

HELP_TEXT = (
    "<b>Команды</b>:\n"
    "• <code>/start</code>, <code>/menu</code> — главное меню\n"
    "• <code>/new &lt;prompt&gt;</code> — принудительно создать новую Devin-сессию\n"
    "• <code>/status</code> — текущая сессия\n"
    "• <code>/settings</code> — настройки чата (snapshot, playbook, лимит ACU)\n"
    "• <code>/reset</code> — забыть активную сессию (настройки сохранятся)\n"
    "• <code>/cancel</code> — отменить ввод значения\n\n"
    "Любой <i>обычный</i> текст: если сессия уже есть — пересылается в неё, "
    "если нет — создаётся новая сессия с этим текстом в качестве промпта."
)

MODEL_INFO_TEXT = (
    "🤖 <b>О выборе модели</b>\n\n"
    "Devin v1 API не позволяет выбирать языковую модель — она управляется "
    "самим Devin (под капотом — Claude). Снаружи через API задать другую "
    "LLM нельзя.\n\n"
    "Ближайший аналог «выбора режима» в Devin — это:\n"
    "• <b>Snapshot</b> — образ окружения, в котором живёт сессия "
    "(установленные инструменты, доступы, репозитории);\n"
    "• <b>Playbook</b> — заранее заготовленный сценарий поведения.\n\n"
    "Их ID можно подставить в настройках чата ниже — и каждая новая сессия "
    "будет создаваться уже с ними."
)


def main_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="💬 Новый чат", callback_data="menu:new"),
                InlineKeyboardButton(text="⚙️ Настройки", callback_data="menu:settings"),
            ],
            [
                InlineKeyboardButton(text="📊 Статус", callback_data="menu:status"),
                InlineKeyboardButton(text="❓ Помощь", callback_data="menu:help"),
            ],
        ]
    )


def settings_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="📌 Snapshot", callback_data="settings:edit:snapshot"),
                InlineKeyboardButton(text="📚 Playbook", callback_data="settings:edit:playbook"),
            ],
            [
                InlineKeyboardButton(text="⚡ Лимит ACU", callback_data="settings:edit:acu"),
                InlineKeyboardButton(text="🤖 Модель", callback_data="settings:model"),
            ],
            [
                InlineKeyboardButton(
                    text="🔁 Сбросить активную сессию", callback_data="settings:reset"
                ),
            ],
            [
                InlineKeyboardButton(text="← Назад", callback_data="menu:main"),
            ],
        ]
    )


def model_info_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="← Назад в настройки", callback_data="menu:settings")],
        ]
    )


def back_to_settings_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="← Назад в настройки", callback_data="menu:settings")],
        ]
    )


def back_to_main_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="← Назад в меню", callback_data="menu:main")],
        ]
    )


def render_settings(state: ChatSession | None) -> str:
    snapshot = _fmt_value(state.snapshot_id if state else None)
    playbook = _fmt_value(state.playbook_id if state else None)
    acu = _fmt_value(state.max_acu_limit if state else None)
    return (
        "⚙️ <b>Настройки чата</b>\n\n"
        f"🤖 <b>Модель</b>: Claude (Devin v1, через API не выбирается)\n"
        f"📌 <b>Snapshot</b>: {snapshot}\n"
        f"📚 <b>Playbook</b>: {playbook}\n"
        f"⚡ <b>Лимит ACU</b>: {acu}\n\n"
        "Жми кнопку, чтобы изменить значение. Пустой ввод или <code>/clear</code> очищают поле."
    )


def render_status(state: ChatSession | None) -> str:
    if state is None or not state.has_active_session:
        return (
            "📊 <b>Статус</b>\n\n"
            "В этом чате нет активной Devin-сессии. Напиши что-нибудь "
            "или нажми «💬 Новый чат» — и я создам новую сессию."
        )
    snapshot = _fmt_value(state.snapshot_id)
    playbook = _fmt_value(state.playbook_id)
    acu = _fmt_value(state.max_acu_limit)
    return (
        "📊 <b>Статус</b>\n\n"
        f"🆔 <code>{state.session_id}</code>\n"
        f"🔗 {state.devin_url or '—'}\n\n"
        "<b>Параметры этой сессии (из настроек на момент создания):</b>\n"
        f"📌 Snapshot: {snapshot}\n"
        f"📚 Playbook: {playbook}\n"
        f"⚡ Лимит ACU: {acu}"
    )


_PROMPT_TEXTS: dict[str, str] = {
    "snapshot": (
        "📌 <b>Snapshot ID</b>\n\n"
        "Пришли ID снапшота, который Devin будет использовать при создании "
        "следующей сессии в этом чате.\n\n"
        "• <code>/clear</code> — очистить (использовать дефолтный)\n"
        "• <code>/cancel</code> — отмена"
    ),
    "playbook": (
        "📚 <b>Playbook ID</b>\n\n"
        "Пришли ID playbook'а, который Devin подгрузит в новую сессию.\n\n"
        "• <code>/clear</code> — очистить\n"
        "• <code>/cancel</code> — отмена"
    ),
    "acu": (
        "⚡ <b>Лимит ACU</b>\n\n"
        "Пришли целое число — потолок расхода ACU за сессию. Например, <code>10</code>.\n\n"
        "• <code>/clear</code> — снять лимит\n"
        "• <code>/cancel</code> — отмена"
    ),
}


def edit_prompt_text(field_name: str) -> str:
    return _PROMPT_TEXTS[field_name]


def edit_prompt_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✖ Отмена", callback_data="settings:cancel")],
        ]
    )


def _fmt_value(value: object) -> str:
    if value is None:
        return NOT_SET
    text = str(value).strip()
    if not text:
        return NOT_SET
    return f"<code>{text}</code>"
