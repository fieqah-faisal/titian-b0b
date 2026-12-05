"""Deliver coordinator-approved messages to residents.

Polls Firestore messages/ for status == "approved" every few seconds, sends
each one on Telegram, then flips its status to "sent". A human approves every
message before it reaches here; the bot never composes or approves anything.

Polling (rather than an on_snapshot listener) is used so that a failed send is
retried naturally on the next poll, and so everything stays on the asyncio
event loop.
"""

from __future__ import annotations

import asyncio
import logging
import time

import telegram
from telegram.error import TelegramError

from .store import Store

logger = logging.getLogger(__name__)

OUTBOX_POLL_SECONDS = 3
RETRY_BACKOFF_SECONDS = 60


class Outbox:
    def __init__(self, store: Store, bot: telegram.Bot) -> None:
        self._store = store
        self._bot = bot
        self._in_flight: set[str] = set()      # send currently in progress
        self._delivered: set[str] = set()      # sent, awaiting mark_sent
        self._next_attempt: dict[str, float] = {}  # id -> backoff deadline
        self._warned_no_chat: set[str] = set()  # logged null chat_id already

    async def run(self) -> None:
        """Poll forever until the task is cancelled."""
        logger.info("outbox started (poll every %ss)", OUTBOX_POLL_SECONDS)
        try:
            while True:
                try:
                    await self.poll_once()
                except Exception:
                    logger.exception("outbox poll failed; continuing")
                await asyncio.sleep(OUTBOX_POLL_SECONDS)
        except asyncio.CancelledError:
            logger.info("outbox stopped")
            raise

    async def poll_once(self) -> None:
        messages = await asyncio.to_thread(self._store.approved_messages)
        now = time.monotonic()
        for message_id, doc in messages:
            await self._handle(message_id, doc, now)

    async def _handle(self, message_id: str, doc: dict, now: float) -> None:
        if message_id in self._in_flight:
            return

        chat_id = doc.get("chat_id")
        if chat_id is None:
            if message_id not in self._warned_no_chat:
                logger.warning(
                    "approved message has null chat_id, leaving untouched (id=%s)",
                    message_id,
                )
                self._warned_no_chat.add(message_id)
            return

        # Already delivered on Telegram; only the status update is outstanding.
        if message_id in self._delivered:
            await self._confirm_sent(message_id)
            return

        deadline = self._next_attempt.get(message_id)
        if deadline is not None and now < deadline:
            return  # still in backoff after a failed send

        self._in_flight.add(message_id)
        try:
            await self._bot.send_message(chat_id=chat_id, text=doc.get("text") or "")
            self._delivered.add(message_id)
            self._next_attempt.pop(message_id, None)
            await self._confirm_sent(message_id)
        except TelegramError as exc:
            self._next_attempt[message_id] = now + RETRY_BACKOFF_SECONDS
            logger.warning(
                "send failed, staying approved for retry (id=%s): %s",
                message_id,
                exc,
            )
        finally:
            self._in_flight.discard(message_id)

    async def _confirm_sent(self, message_id: str) -> None:
        """Try to flip status to sent; drop tracking once resolved."""
        try:
            changed = await asyncio.to_thread(self._store.mark_sent, message_id)
        except Exception:
            # Keep in _delivered so we retry the status update, not the send.
            logger.exception("mark_sent failed, will retry (id=%s)", message_id)
            return
        # Either we changed it, or someone else already did: either way, done.
        self._delivered.discard(message_id)
        if changed:
            logger.info("message delivered and marked sent (id=%s)", message_id)
