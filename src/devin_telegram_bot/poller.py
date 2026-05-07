"""Background poller that forwards new Devin messages to Telegram chats."""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING

from .devin_client import DevinAPIError, DevinClient, SessionMessage
from .session_store import ChatSession, SessionStore

if TYPE_CHECKING:
    from aiogram import Bot

log = logging.getLogger(__name__)

# Message types we forward to the Telegram chat. Anything else (user echoes,
# system noise) is ignored.
FORWARDABLE_TYPES = frozenset({"devin_message"})

# Cap how many event IDs we remember per chat to avoid unbounded growth.
MAX_REMEMBERED_EVENTS = 500


class DevinPoller:
    """Periodically polls each known Devin session and forwards new messages."""

    def __init__(
        self,
        bot: Bot,
        devin: DevinClient,
        store: SessionStore,
        interval_seconds: float,
    ) -> None:
        self._bot = bot
        self._devin = devin
        self._store = store
        self._interval = interval_seconds
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()

    def start(self) -> None:
        if self._task is not None:
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._run(), name="devin-poller")

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            await self._task
            self._task = None

    async def _run(self) -> None:
        log.info("Devin poller started (interval=%.1fs)", self._interval)
        try:
            while not self._stop_event.is_set():
                try:
                    await self._poll_once()
                except Exception:
                    # Keep the poller alive across unexpected per-cycle errors.
                    log.exception("Unhandled error in poll cycle")
                try:
                    await asyncio.wait_for(self._stop_event.wait(), timeout=self._interval)
                except TimeoutError:
                    continue
        finally:
            log.info("Devin poller stopped")

    async def _poll_once(self) -> None:
        chats = await self._store.all_chats()
        if not chats:
            return
        for chat_id, state in chats.items():
            if state.session_id is None:
                continue
            await self._poll_chat(chat_id, state)

    async def _poll_chat(self, chat_id: int, state: ChatSession) -> None:
        assert state.session_id is not None
        try:
            details = await self._devin.get_session(state.session_id)
        except DevinAPIError as exc:
            log.warning(
                "Failed to fetch Devin session %s for chat %s: %s",
                state.session_id,
                chat_id,
                exc,
            )
            return

        new_messages = self._select_new_messages(details.messages, state)
        if not new_messages:
            return

        delivered_event_ids: list[str] = []
        for msg in new_messages:
            try:
                await self._bot.send_message(chat_id, _format_message(msg))
            except Exception:
                # If a single delivery fails, stop and retry from the same point next cycle.
                log.exception("Failed to deliver message %s to chat %s", msg.event_id, chat_id)
                break
            delivered_event_ids.append(msg.event_id)

        if not delivered_event_ids:
            return

        remembered = list(state.forwarded_event_ids)
        remembered.extend(delivered_event_ids)
        if len(remembered) > MAX_REMEMBERED_EVENTS:
            remembered = remembered[-MAX_REMEMBERED_EVENTS:]

        await self._store.update(
            chat_id,
            last_forwarded_event_id=delivered_event_ids[-1],
            forwarded_event_ids=remembered,
        )

    @staticmethod
    def _select_new_messages(
        messages: list[SessionMessage],
        state: ChatSession,
    ) -> list[SessionMessage]:
        seen = set(state.forwarded_event_ids)
        new: list[SessionMessage] = []
        for msg in messages:
            if msg.type not in FORWARDABLE_TYPES:
                continue
            if msg.event_id in seen:
                continue
            new.append(msg)
        return new


def _format_message(msg: SessionMessage) -> str:
    text = msg.message.strip() or "(empty Devin message)"
    # Telegram has a 4096 char limit per message — truncate gracefully.
    if len(text) > 4000:
        text = text[:3990] + "\n…[truncated]"
    return text
