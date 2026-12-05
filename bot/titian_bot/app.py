"""Application wiring for the Titian Telegram bot.

Starts the Telegram application (long polling) and the outbox poll loop in one
asyncio process. Fails fast with a clear message if configuration is missing.
Launched via bot/run.py, which calls main().
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import sys

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from .config import ConfigError, load_config
from .intake import Intake, log_error
from .outbox import Outbox
from .store import Store

logger = logging.getLogger("titian.bot")


def configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    # httpx logs every request URL at INFO, and Telegram URLs embed the bot
    # token. Silence it so the token never reaches the logs.
    logging.getLogger("httpx").setLevel(logging.WARNING)


def register_handlers(app: Application, intake: Intake) -> None:
    private = filters.ChatType.PRIVATE
    app.add_handler(CommandHandler("start", intake.handle_start, filters=private))
    app.add_handler(
        MessageHandler(private & filters.TEXT & ~filters.COMMAND, intake.handle_text)
    )
    app.add_handler(MessageHandler(private & filters.PHOTO, intake.handle_photo))
    app.add_handler(MessageHandler(private & filters.LOCATION, intake.handle_location))
    app.add_error_handler(log_error)


async def _start_outbox(app: Application) -> None:
    # Confirm the token works by asking Telegram who we are. This runs after the
    # connection is up, so a bad token surfaces here as a clear error.
    me = await app.bot.get_me()
    logger.info("connected to Telegram as @%s (id=%s)", me.username, me.id)

    # Start the poll loop as a plain asyncio task. We hold the reference so it
    # can be cancelled and awaited cleanly on shutdown.
    outbox: Outbox = app.bot_data["outbox"]
    app.bot_data["outbox_task"] = asyncio.create_task(outbox.run())


async def _stop_outbox(app: Application) -> None:
    task: asyncio.Task | None = app.bot_data.get("outbox_task")
    if task is not None:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


def main() -> None:
    configure_logging()

    try:
        config = load_config()
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        sys.exit(1)

    store = Store(config.credentials_path)
    intake = Intake(store, config.sender_salt)

    app = (
        Application.builder()
        .token(config.telegram_token)
        .post_init(_start_outbox)
        .post_shutdown(_stop_outbox)
        .build()
    )
    app.bot_data["outbox"] = Outbox(store, app.bot)

    register_handlers(app, intake)

    logger.info("Titian bot starting (long polling)")
    app.run_polling(allowed_updates=[Update.MESSAGE])
