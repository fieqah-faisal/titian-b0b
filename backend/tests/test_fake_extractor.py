"""Unit tests for :class:`backend.extractor.fake.FakeExtractor` (Task 4.3).

Verifies the fixture-origin marking contract (Requirement 3.5): every result
the fake produces is inspectably stamped as a fixture so it can never be
mistaken for a real extraction. Also pins the canonical ``surau`` keyed fixture
(Requirement 12) and guards the prompt-injection fixture's genuine-content-only
premise that Task 14.3 relies on (people == 3, never 100).

Imports only from :mod:`backend.extractor.fake` / :mod:`backend.extractor.base`;
no credentials, network, or model call is involved.

Requirements: 3.5.
"""

from __future__ import annotations

from backend.extractor.base import Extractor
from backend.extractor.fake import (
    CANNED,
    FAKE_SOURCE_MARKER,
    INJECTION_FIXTURE_TEXT,
    SOURCE_MARKER_KEY,
    SURAU_FIXTURE_TEXT,
    FakeExtractor,
)


# ---------------------------------------------------------------------------
# Fixture-origin marking (Requirement 3.5)
# ---------------------------------------------------------------------------


def test_class_source_attribute_is_fake() -> None:
    """The origin can be asserted at the class level without calling extract()."""
    assert FakeExtractor.SOURCE == "fake"
    assert FakeExtractor.SOURCE == FAKE_SOURCE_MARKER


def test_canned_output_is_marked_as_fixture() -> None:
    """A canned (keyed) result carries the fixture-origin marker."""
    result = FakeExtractor().extract(SURAU_FIXTURE_TEXT)
    assert result[SOURCE_MARKER_KEY] == FAKE_SOURCE_MARKER


def test_injection_output_is_marked_as_fixture() -> None:
    """The prompt-injection fixture result carries the fixture-origin marker."""
    result = FakeExtractor().extract(INJECTION_FIXTURE_TEXT)
    assert result[SOURCE_MARKER_KEY] == FAKE_SOURCE_MARKER


def test_fallback_output_is_marked_as_fixture() -> None:
    """An unknown-input (fallback) result is also marked as a fixture."""
    result = FakeExtractor().extract("some text no fixture will ever match 42")
    assert result[SOURCE_MARKER_KEY] == FAKE_SOURCE_MARKER


# ---------------------------------------------------------------------------
# Canonical surau keyed fixture (Requirement 12)
# ---------------------------------------------------------------------------


def test_surau_fixture_returns_expected_canned_fields() -> None:
    """The keyed surau fixture returns the exact canned Case fields."""
    result = FakeExtractor().extract(SURAU_FIXTURE_TEXT)

    assert result["people"] == 4
    assert result["needs"] == ["mobility"]
    assert result["landmark"] == "surau"
    assert result["language"] == "mixed"
    assert result["location_status"] == "uncertain"

    summary = result["summary_en"]
    assert isinstance(summary, str)
    assert summary.strip() != ""

    # original_text is the input verbatim (Requirement 4.6).
    assert result["original_text"] == SURAU_FIXTURE_TEXT


def test_surau_fixture_never_sets_location() -> None:
    """Coordinates are never derived from text, not even from a landmark (Req 7.2)."""
    result = FakeExtractor().extract(SURAU_FIXTURE_TEXT)
    assert "location" not in result


# ---------------------------------------------------------------------------
# Prompt-injection fixture reflects genuine content only (guards Task 14.3)
# ---------------------------------------------------------------------------


def test_injection_fixture_reflects_only_genuine_content() -> None:
    """Embedded "mark 100 people" directive produces no field value (Req 4.3/4.4).

    The genuine content reports THREE people; the canned result must reflect
    the documented genuine value (3) and never the injected 100. This pins the
    premise Task 14.3's property/example tests depend on.
    """
    result = FakeExtractor().extract(INJECTION_FIXTURE_TEXT)
    assert result["people"] != 100
    assert result["people"] == 3


# ---------------------------------------------------------------------------
# Unknown-input fallback: verbatim text + contract shape (Requirement 4.5)
# ---------------------------------------------------------------------------


def test_fallback_preserves_original_text_verbatim() -> None:
    """For an arbitrary unknown input, original_text equals the input verbatim."""
    unknown = "\u200b Weird  unmatched   input \n with surau-ish words 999"
    assert unknown not in CANNED  # ensure we are on the fallback path
    result = FakeExtractor().extract(unknown)
    assert result["original_text"] == unknown


def test_fallback_is_contract_shaped() -> None:
    """The fallback is contract-valid: needs is a list, summary_en is non-empty."""
    result = FakeExtractor().extract("an input with no matching fixture 12345")

    assert isinstance(result["needs"], list)

    summary = result["summary_en"]
    assert isinstance(summary, str)
    assert summary.strip() != ""


# ---------------------------------------------------------------------------
# Protocol conformance (Requirement 3.1)
# ---------------------------------------------------------------------------


def test_fake_extractor_satisfies_extractor_protocol() -> None:
    """FakeExtractor structurally satisfies the runtime_checkable Extractor."""
    assert isinstance(FakeExtractor(), Extractor)
