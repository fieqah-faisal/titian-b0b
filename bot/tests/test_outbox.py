"""Tests for the outbox poll loop (correctness properties 5, 6, 7)."""

import asyncio

import pytest
from telegram.error import TelegramError

from titian_bot.outbox import Outbox


class FakeStore:
    """In-memory stand-in for Store.

    docs maps message_id -> {"status": ..., "chat_id": ..., "text": ...}.
    mark_sent mimics the approved->sent transaction.
    """

    def __init__(self, docs):
        self.docs = docs
        self.mark_sent_calls = []
        self.mark_sent_fail_times = 0

    def approved_messages(self):
        return [
            (mid, dict(doc))
            for mid, doc in self.docs.items()
            if doc.get("status") == "approved"
        ]

    def mark_sent(self, message_id):
        self.mark_sent_calls.append(message_id)
        if self.mark_sent_fail_times > 0:
            self.mark_sent_fail_times -= 1
            raise RuntimeError("transient firestore error")
        doc = self.docs.get(message_id)
        if not doc or doc.get("status") != "approved":
            return False
        doc["status"] = "sent"
        return True


class FakeBot:
    def __init__(self, fail_ids=()):
        self.sent = []  # list of (chat_id, text)
        self.fail_ids = set(fail_ids)
        self._chat_to_id = {}

    def bind(self, docs):
        # Map chat_id -> message_id so we can simulate per-message failures.
        self._chat_to_id = {d["chat_id"]: mid for mid, d in docs.items() if d.get("chat_id")}

    async def send_message(self, chat_id, text):
        mid = self._chat_to_id.get(chat_id)
        if mid in self.fail_ids:
            raise TelegramError("blocked by user")
        self.sent.append((chat_id, text))


def run(coro):
    return asyncio.run(coro)


def test_sends_only_approved_with_chat_id():
    docs = {
        "a": {"status": "approved", "chat_id": "100", "text": "hi"},
        "b": {"status": "waiting", "chat_id": "101", "text": "later"},
        "c": {"status": "sent", "chat_id": "102", "text": "done"},
        "d": {"status": "sent_by_phone", "chat_id": "103", "text": "phoned"},
        "e": {"status": "approved", "chat_id": None, "text": "no chat"},
    }
    store = FakeStore(docs)
    bot = FakeBot()
    bot.bind(docs)
    outbox = Outbox(store, bot)

    run(outbox.poll_once())

    assert bot.sent == [("100", "hi")]
    assert docs["a"]["status"] == "sent"
    assert docs["b"]["status"] == "waiting"
    assert docs["c"]["status"] == "sent"
    assert docs["d"]["status"] == "sent_by_phone"
    assert docs["e"]["status"] == "approved"  # null chat_id untouched
    assert store.mark_sent_calls == ["a"]


def test_delivered_once_even_if_mark_sent_fails():
    docs = {"a": {"status": "approved", "chat_id": "100", "text": "hi"}}
    store = FakeStore(docs)
    store.mark_sent_fail_times = 2  # first two mark_sent calls raise
    bot = FakeBot()
    bot.bind(docs)
    outbox = Outbox(store, bot)

    # Status stays approved while mark_sent keeps failing, so the doc keeps
    # appearing. The send must happen only once.
    run(outbox.poll_once())
    run(outbox.poll_once())
    run(outbox.poll_once())

    assert bot.sent == [("100", "hi")]       # sent exactly once
    assert docs["a"]["status"] == "sent"     # eventually marked
    assert len(store.mark_sent_calls) == 3   # retried the update, not the send


def test_failed_send_stays_approved_and_retries():
    docs = {"a": {"status": "approved", "chat_id": "100", "text": "hi"}}
    store = FakeStore(docs)
    bot = FakeBot(fail_ids={"a"})
    bot.bind(docs)
    outbox = Outbox(store, bot)

    run(outbox.poll_once())

    assert bot.sent == []
    assert docs["a"]["status"] == "approved"   # left for retry
    assert store.mark_sent_calls == []         # never marked after a failed send
    assert "a" in outbox._next_attempt         # backoff recorded


def test_backoff_blocks_immediate_retry():
    docs = {"a": {"status": "approved", "chat_id": "100", "text": "hi"}}
    store = FakeStore(docs)
    bot = FakeBot(fail_ids={"a"})
    bot.bind(docs)
    outbox = Outbox(store, bot)

    run(outbox.poll_once())  # fails, sets backoff
    # Make the send succeed now, but backoff should still block this poll.
    bot.fail_ids.clear()
    run(outbox.poll_once())

    assert bot.sent == []  # still within 60s backoff window
