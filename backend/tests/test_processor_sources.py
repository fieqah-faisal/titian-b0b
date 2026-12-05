"""Tests for the pending-text-report predicate: paste + telegram, text-only.

Covers the Checkpoint 1.5 extension that accepts source "telegram" in addition
to "paste", while still skipping image-only (no text) and processed reports.
"""

from __future__ import annotations

from backend.processor import _TEXT_SOURCES, _is_pending_text_report


def test_paste_with_text_is_pending():
    assert _is_pending_text_report({"source": "paste", "text": "help", "processed": False})


def test_telegram_with_text_is_pending():
    assert _is_pending_text_report({"source": "telegram", "text": "tolong", "processed": False})


def test_telegram_image_only_is_skipped():
    # text null, image present -> screenshots out of scope for C1 -> skip.
    assert not _is_pending_text_report(
        {"source": "telegram", "text": None, "image_b64": "x", "processed": False}
    )


def test_processed_report_is_skipped():
    assert not _is_pending_text_report({"source": "telegram", "text": "hi", "processed": True})


def test_other_source_is_skipped():
    assert not _is_pending_text_report({"source": "sms", "text": "hi", "processed": False})


def test_empty_text_is_skipped():
    assert not _is_pending_text_report({"source": "paste", "text": "", "processed": False})


def test_non_string_text_is_skipped():
    assert not _is_pending_text_report({"source": "paste", "text": 123, "processed": False})


def test_text_sources_constant():
    assert set(_TEXT_SOURCES) == {"paste", "telegram"}
