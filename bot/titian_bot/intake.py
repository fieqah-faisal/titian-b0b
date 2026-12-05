"""Telegram message handlers that turn resident messages into reports.

Each supported message (text, photo, location) becomes exactly one report.
/start sends a welcome. Everything else is ignored. One message failing never
stops the bot.
"""

from __future__ import annotations

import asyncio
import logging

from telegram import Update
from telegram.ext import ContextTypes

from .images import ImageError, to_stored_image
from .messages_text import ACKNOWLEDGEMENT, welcome_for
from .reports import build_report
from .store import Store

logger = logging.getLogger(__name__)


class Intake:
    """Holds the dependencies the handlers need."""

    def __init__(self, store: Store, salt: str) -> None:
        self._store = store
        self._salt = salt

    async def handle_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        message = update.effective_message
        if message is None:
            return
        user = update.effective_user
        language_code = user.language_code if user else None
        try:
            await message.reply_text(welcome_for(language_code))
        except Exception:
            logger.exception("failed to send welcome")

    async def handle_text(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        message = update.effective_message
        if message is None:
            return
        await self._store_and_ack(
            message, kind="text", text=message.text
        )

    async def handle_location(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        message = update.effective_message
        if message is None or message.location is None:
            return
        loc = {"lat": message.location.latitude, "lon": message.location.longitude}
        await self._store_and_ack(message, kind="location", location=loc)

    async def handle_photo(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        message = update.effective_message
        if message is None or not message.photo:
            return

        # message.photo is ordered smallest to largest; take the largest.
        largest = message.photo[-1]
        try:
            tg_file = await largest.get_file()
            raw = bytes(await tg_file.download_as_bytearray())
            image_b64 = await asyncio.to_thread(to_stored_image, raw)
        except ImageError as exc:
            logger.warning(
                "photo conversion failed, no report written (message_id=%s): %s",
                message.message_id,
                exc,
            )
            return
        except Exception:
            logger.exception(
                "photo download failed, no report written (message_id=%s)",
                message.message_id,
            )
            return

        await self._store_and_ack(
            message, kind="photo", text=message.caption, image_b64=image_b64
        )

    async def _store_and_ack(
        self,
        message,
        *,
        kind: str,
        text: str | None = None,
        image_b64: str | None = None,
        location: dict | None = None,
    ) -> None:
        chat_id = str(message.chat_id)
        report = build_report(
            chat_id=chat_id,
            salt=self._salt,
            text=text,
            image_b64=image_b64,
            location=location,
        )
        try:
            doc_id = await asyncio.to_thread(self._store.add_report, report)
        except Exception:
            # Report not stored: do not acknowledge, keep running.
            logger.exception(
                "failed to store report (kind=%s message_id=%s)",
                kind,
                message.message_id,
            )
            return

        logger.info("report stored id=%s kind=%s", doc_id, kind)

        try:
            await message.reply_text(ACKNOWLEDGEMENT)
        except Exception:
            # Report is already stored; a failed ack is not fatal.
            logger.warning("failed to send acknowledgement for report id=%s", doc_id)


async def log_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """App-level handler so one bad update never stops the bot."""
    logger.error("unhandled error while processing an update", exc_info=context.error)
