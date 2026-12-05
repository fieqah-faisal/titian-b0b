"""Configuration and secrets loading for the Titian Telegram bot.

Reads settings from the environment (and a .env file when present), fails fast
with a clear error if anything is missing, and keeps secrets out of reprs so
they cannot leak into a traceback or log.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

# Repo root is three levels up from this file:
#   config.py -> titian_bot/ -> bot/ -> <repo root>
# A relative credentials path (e.g. the "serviceAccount.json" in .env.example)
# is resolved against it, so the bot finds the key no matter which directory it
# is started from.
REPO_ROOT = Path(__file__).resolve().parents[2]


class ConfigError(Exception):
    """Raised when required configuration is missing or invalid."""


@dataclass(frozen=True)
class Config:
    telegram_token: str
    credentials_path: str
    sender_salt: str

    def __repr__(self) -> str:  # keep secrets out of logs and tracebacks
        return (
            f"Config(telegram_token='***', "
            f"credentials_path={self.credentials_path!r}, "
            f"sender_salt='***')"
        )


def load_config() -> Config:
    """Load and validate configuration.

    Raises:
        ConfigError: if any required variable is missing/empty, or the
            credentials file does not exist.
    """
    load_dotenv()

    token = (os.getenv("TELEGRAM_TOKEN") or "").strip()
    credentials_raw = (os.getenv("GOOGLE_APPLICATION_CREDENTIALS") or "").strip()
    salt = os.getenv("SENDER_SALT") or ""

    missing = []
    if not token:
        missing.append("TELEGRAM_TOKEN")
    if not credentials_raw:
        missing.append("GOOGLE_APPLICATION_CREDENTIALS")
    if not salt:
        missing.append("SENDER_SALT")

    if missing:
        raise ConfigError(
            "Missing required configuration: "
            + ", ".join(missing)
            + ". Set them in the environment or a .env file."
        )

    credentials_path = Path(credentials_raw)
    if not credentials_path.is_absolute():
        credentials_path = REPO_ROOT / credentials_path

    if not credentials_path.is_file():
        raise ConfigError(
            "GOOGLE_APPLICATION_CREDENTIALS points to a file that does not "
            f"exist: {credentials_path}"
        )

    return Config(
        telegram_token=token,
        credentials_path=str(credentials_path),
        sender_salt=salt,
    )
