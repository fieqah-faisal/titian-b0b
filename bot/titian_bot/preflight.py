"""Check configuration before running the bot.

Run this first to confirm the token and service account are usable, without
starting the full bot:

    python bot/preflight.py

It verifies:
  1. .env / environment has all required values (via load_config).
  2. The Telegram token is valid, by calling getMe.
  3. The service account key loads and Firestore is reachable.

Secrets are never printed. Exit code is 0 on success, 1 on any failure.
"""

from __future__ import annotations

import asyncio
import sys

from .config import ConfigError, load_config


def _fail(message: str) -> None:
    print(f"[FAIL] {message}")
    sys.exit(1)


async def _check_telegram(token: str) -> None:
    import telegram

    bot = telegram.Bot(token)
    async with bot:
        me = await bot.get_me()
    print(f"[ OK ] Telegram token valid: @{me.username} (id={me.id})")


def _check_firestore(credentials_path: str) -> None:
    from .store import Store

    store = Store(credentials_path)
    # A cheap read that touches Firestore and confirms access.
    store.approved_messages()
    print("[ OK ] Firestore reachable with the service account key")


def main() -> None:
    print("Titian bot preflight")
    print("-" * 40)

    try:
        config = load_config()
    except ConfigError as exc:
        _fail(str(exc))
        return  # unreachable; keeps type checkers happy
    print("[ OK ] Configuration loaded (TELEGRAM_TOKEN, "
          "GOOGLE_APPLICATION_CREDENTIALS, SENDER_SALT present)")

    try:
        asyncio.run(_check_telegram(config.telegram_token))
    except Exception as exc:
        _fail(f"Telegram token check failed: {type(exc).__name__}: {exc}")

    try:
        _check_firestore(config.credentials_path)
    except Exception as exc:
        _fail(f"Firestore check failed: {type(exc).__name__}: {exc}")

    print("-" * 40)
    print("All checks passed. Start the bot with:  python bot/run.py")


if __name__ == "__main__":
    main()
