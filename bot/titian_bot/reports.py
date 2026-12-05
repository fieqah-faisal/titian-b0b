"""Build report documents for Firestore reports/.

Pure functions: no Firestore, no Telegram, no I/O. The text and any other
resident content is stored verbatim and never interpreted as a command.
"""

from __future__ import annotations

import hashlib
from typing import Any

from firebase_admin import firestore


def sender_hash(chat_id: str, salt: str) -> str:
    """Lowercase hex SHA-256 of chat_id concatenated with the salt."""
    return hashlib.sha256((chat_id + salt).encode("utf-8")).hexdigest()


def build_report(
    *,
    chat_id: str,
    salt: str,
    text: str | None = None,
    image_b64: str | None = None,
    location: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Return a report dict with exactly the 9 contract fields.

    See the reports/ contract in AGENTS.md. received_at is a Firestore server
    timestamp sentinel, resolved when the document is written.
    """
    return {
        "source": "telegram",
        "text": text,
        "image_b64": image_b64,
        "location": location,
        "chat_id": chat_id,
        "sender_hash": sender_hash(chat_id, salt),
        "received_at": firestore.SERVER_TIMESTAMP,
        "processed": False,
        "case_id": None,
    }
