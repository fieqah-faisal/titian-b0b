"""Firestore access for the bot.

The only three operations the bot performs on Firestore live here:
  - create a report in reports/
  - read approved messages/
  - flip a message's status from "approved" to "sent"

The bot never touches cases/, roads/, plans/ or log/, and only ever writes the
status field of a message.
"""

from __future__ import annotations

import logging
from typing import Any

import firebase_admin
from firebase_admin import credentials, firestore
from google.cloud.firestore_v1.base_query import FieldFilter

logger = logging.getLogger(__name__)


class Store:
    def __init__(self, credentials_path: str) -> None:
        # initialize_app can only run once per process; guard for safety.
        if not firebase_admin._apps:
            cred = credentials.Certificate(credentials_path)
            firebase_admin.initialize_app(cred)
        self._db = firestore.client()

    def add_report(self, report: dict[str, Any]) -> str:
        """Create a report and return its new document id."""
        _, ref = self._db.collection("reports").add(report)
        return ref.id

    def approved_messages(self) -> list[tuple[str, dict[str, Any]]]:
        """Return (id, data) for every message with status == 'approved'."""
        query = self._db.collection("messages").where(
            filter=FieldFilter("status", "==", "approved")
        )
        return [(doc.id, doc.to_dict() or {}) for doc in query.stream()]

    def mark_sent(self, message_id: str) -> bool:
        """Set status to 'sent', but only if it is still 'approved'.

        Returns True if this call made the change, False if the document was
        missing or had already moved on (e.g. a coordinator set it to
        'sent_by_phone'). Only the status field is written.
        """
        ref = self._db.collection("messages").document(message_id)
        transaction = self._db.transaction()
        return _mark_sent_txn(transaction, ref)


@firestore.transactional
def _mark_sent_txn(transaction, ref) -> bool:
    snapshot = ref.get(transaction=transaction)
    if not snapshot.exists:
        return False
    if (snapshot.to_dict() or {}).get("status") != "approved":
        return False
    transaction.update(ref, {"status": "sent"})
    return True
