# Feature: checkpoint1-sos-intake, Property 8: Missing or empty summary_en (or uncoercible result) is rejected with no write
"""Property test for Property 8 of the Checkpoint 1 SOS-intake design.

*For any* extractor result in which ``summary_en`` is missing, not a string, or
empty/whitespace-only, or which otherwise cannot be coerced to the ``cases/``
contract, :func:`backend.validator.validate` rejects the result: ``ok is
False``, ``case is None``, and ``reason`` is a non-empty string. Because the
validator is the single enforcement point and returns a value (never writes),
a rejection is exactly what makes the processor leave ``report.processed ==
false`` and record a rejected outcome — so "rejected with no write" is observed
here as the rejection shape of the result (Requirements 5.7, 5.8, 9.2).

A positive control confirms the suite is not vacuously rejecting everything: a
fully valid output with a non-empty ``summary_en`` IS accepted.

**Validates: Requirements 5.7, 5.8, 9.2**

Pure, offline Hypothesis + pytest — no network, no Firestore.
"""

from __future__ import annotations

from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from backend.schema import (
    CASE_LANDMARK,
    CASE_LANGUAGE,
    CASE_LOCATION_STATUS,
    CASE_NEEDS,
    CASE_PEOPLE,
    CASE_SUMMARY_EN,
    Language,
    Location_Status_Enum,
    Needs_Enum,
)
from backend.validator import validate

# A sentinel meaning "do not put the summary_en key in the dict at all", so the
# "key absent" rejection path is covered distinctly from an explicit null.
_OMIT = object()


def _assert_rejected(result: Any) -> None:
    """Assert a :class:`ValidationResult` has the rejected shape.

    The invariant for Property 8: a result lacking a usable ``summary_en`` (or
    otherwise uncoercible) is always rejected, so NO case is produced and a
    non-empty human-readable ``reason`` is recorded.
    """
    assert result.ok is False
    assert result.case is None
    assert isinstance(result.reason, str)
    assert result.reason.strip() != ""


# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

# An "otherwise-valid" bundle of the non-summary fields so that the ONLY reason
# a result is rejected is the bad summary_en. Values are drawn from the valid
# input space the validator accepts.
_valid_people = st.one_of(
    st.none(),
    st.integers(min_value=0, max_value=10_000),
    st.integers(min_value=0, max_value=1_000).map(float),  # integer-valued float
    st.integers(min_value=0, max_value=1_000).map(str),    # numeric string
)
_valid_needs = st.lists(st.sampled_from(sorted(Needs_Enum)), max_size=6)
_valid_landmark = st.one_of(st.none(), st.text(max_size=40))
_valid_language = st.sampled_from(sorted(Language))
_valid_location_status = st.sampled_from(sorted(Location_Status_Enum))

# Bad summary_en values: not a string (int/list/dict/float/bool), None, empty
# string, or whitespace-only. The absent-key case is handled via _OMIT below.
_bad_summary_value = st.one_of(
    st.none(),
    st.integers(),
    st.floats(allow_nan=False, allow_infinity=False),
    st.booleans(),
    st.lists(st.text(max_size=5), max_size=3),
    st.dictionaries(st.text(max_size=3), st.text(max_size=3), max_size=2),
    st.just(""),
    st.sampled_from(["   ", "\t", "\n", " \t\n ", "\r\n"]),  # whitespace-only
)


@st.composite
def _outputs_with_bad_summary(draw: st.DrawFn) -> dict[str, Any]:
    """Build an otherwise-valid extractor_output whose summary_en is unusable.

    The summary_en is either omitted entirely (key absent) or set to a bad
    value (None, non-string, empty, or whitespace-only).
    """
    out: dict[str, Any] = {
        CASE_PEOPLE: draw(_valid_people),
        CASE_NEEDS: draw(_valid_needs),
        CASE_LANDMARK: draw(_valid_landmark),
        CASE_LANGUAGE: draw(_valid_language),
        CASE_LOCATION_STATUS: draw(_valid_location_status),
    }
    summary = draw(st.one_of(st.just(_OMIT), _bad_summary_value))
    if summary is not _OMIT:
        out[CASE_SUMMARY_EN] = summary
    return out


# ---------------------------------------------------------------------------
# Property 8 — missing / non-string / empty / whitespace summary_en is rejected
# ---------------------------------------------------------------------------


@settings(max_examples=200)
@given(extractor_output=_outputs_with_bad_summary(), report_text=st.text(max_size=200))
def test_missing_or_empty_summary_is_rejected(
    extractor_output: dict[str, Any], report_text: str
) -> None:
    """A missing/None/non-string/empty/whitespace summary_en always rejects."""
    # Precondition: the only thing wrong with this output is summary_en.
    summary = extractor_output.get(CASE_SUMMARY_EN, _OMIT)
    unusable = (
        summary is _OMIT
        or not isinstance(summary, str)
        or summary.strip() == ""
    )
    assert unusable, "generator must only emit unusable summary_en values"

    result = validate(extractor_output, report_text)
    _assert_rejected(result)


# ---------------------------------------------------------------------------
# Property 8 (continued) — other uncoercible results are rejected too
# ---------------------------------------------------------------------------

# A present, non-null, uncoercible people value (not integer-valued, not
# numeric, or a bool which is not a head count).
_uncoercible_people = st.sampled_from(["lots", "n/a", "", "   ", 4.5, True, False])

# A present language that is not a Language member and cannot be coerced.
_invalid_language = st.sampled_from(["fr", "EN", "english", "malay", "", "mixed "])

# A present location_status that is not a Location_Status_Enum member.
_invalid_location_status = st.sampled_from(
    ["pending", "LOCATED", "confirmed ", "done", "", "near"]
)


@settings(max_examples=200)
@given(
    bad_people=_uncoercible_people,
    report_text=st.text(max_size=120),
)
def test_uncoercible_people_is_rejected(bad_people: Any, report_text: str) -> None:
    """A present, non-null, uncoercible people value rejects (Req 5.5)."""
    out = {
        CASE_SUMMARY_EN: "A valid non-empty summary.",
        CASE_PEOPLE: bad_people,
        CASE_NEEDS: ["mobility"],
        CASE_LANGUAGE: "en",
        CASE_LOCATION_STATUS: "unknown",
    }
    _assert_rejected(validate(out, report_text))


@settings(max_examples=200)
@given(
    bad_language=_invalid_language,
    report_text=st.text(max_size=120),
)
def test_invalid_language_is_rejected(bad_language: str, report_text: str) -> None:
    """A present non-member language rejects (Req 5.4)."""
    out = {
        CASE_SUMMARY_EN: "A valid non-empty summary.",
        CASE_PEOPLE: 4,
        CASE_NEEDS: ["medical"],
        CASE_LANGUAGE: bad_language,
        CASE_LOCATION_STATUS: "unknown",
    }
    _assert_rejected(validate(out, report_text))


@settings(max_examples=200)
@given(
    bad_status=_invalid_location_status,
    report_text=st.text(max_size=120),
)
def test_invalid_location_status_is_rejected(
    bad_status: str, report_text: str
) -> None:
    """A present non-member location_status rejects (Req 5.4)."""
    out = {
        CASE_SUMMARY_EN: "A valid non-empty summary.",
        CASE_PEOPLE: 4,
        CASE_NEEDS: ["elderly"],
        CASE_LANGUAGE: "bm",
        CASE_LOCATION_STATUS: bad_status,
    }
    _assert_rejected(validate(out, report_text))


# Parametrized concrete examples (fast, explicit edge cases) complementing the
# property tests above.
@pytest.mark.parametrize(
    "extractor_output",
    [
        {},  # summary_en absent entirely
        {CASE_SUMMARY_EN: None},  # explicit null
        {CASE_SUMMARY_EN: ""},  # empty string
        {CASE_SUMMARY_EN: "   "},  # whitespace-only
        {CASE_SUMMARY_EN: "\t\n"},  # whitespace-only (tabs/newlines)
        {CASE_SUMMARY_EN: 7},  # non-string (int)
        {CASE_SUMMARY_EN: ["s"]},  # non-string (list)
        {CASE_SUMMARY_EN: "ok", CASE_PEOPLE: "lots"},  # uncoercible people
        {CASE_SUMMARY_EN: "ok", CASE_PEOPLE: 4.5},  # non-integer people
        {CASE_SUMMARY_EN: "ok", CASE_PEOPLE: True},  # bool is not a head count
        {CASE_SUMMARY_EN: "ok", CASE_LANGUAGE: "french"},  # bad language
        {CASE_SUMMARY_EN: "ok", CASE_LOCATION_STATUS: "pending"},  # bad status
        "not a dict at all",  # top-level non-dict is uncoercible
        None,  # top-level None is uncoercible
    ],
)
def test_uncoercible_examples_are_rejected(extractor_output: Any) -> None:
    """Concrete uncoercible results are rejected with no case produced."""
    _assert_rejected(validate(extractor_output, "some report text"))


# ---------------------------------------------------------------------------
# Positive control — a fully valid output IS accepted
# ---------------------------------------------------------------------------


def test_positive_control_valid_output_is_accepted() -> None:
    """A fully valid output with a non-empty summary_en is accepted.

    Guards against a vacuous suite that rejects everything: this proves the
    validator can and does accept a well-formed result.
    """
    out = {
        CASE_PEOPLE: 4,
        CASE_NEEDS: ["mobility"],
        CASE_LANDMARK: "surau",
        CASE_LANGUAGE: "mixed",
        CASE_LOCATION_STATUS: "uncertain",
        CASE_SUMMARY_EN: "4 people behind the surau; an elderly woman cannot walk.",
    }
    report_text = "Kami 4 orang belakang surau, mak tak boleh jalan"
    result = validate(out, report_text)

    assert result.ok is True
    assert result.reason is None
    assert result.case is not None
    assert result.case[CASE_SUMMARY_EN].strip() != ""
    assert result.case["original_text"] == report_text


@settings(max_examples=100)
@given(
    summary=st.text(min_size=1, max_size=80).filter(lambda s: s.strip() != ""),
    report_text=st.text(max_size=120),
)
def test_positive_control_property_nonempty_summary_accepted(
    summary: str, report_text: str
) -> None:
    """For any non-empty summary_en with otherwise-valid fields, accept holds."""
    out = {
        CASE_PEOPLE: None,
        CASE_NEEDS: [],
        CASE_LANDMARK: None,
        CASE_LANGUAGE: "en",
        CASE_LOCATION_STATUS: "unknown",
        CASE_SUMMARY_EN: summary,
    }
    result = validate(out, report_text)
    assert result.ok is True
    assert result.reason is None
    assert result.case is not None
