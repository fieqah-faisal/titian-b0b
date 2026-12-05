# Feature: checkpoint1-sos-intake, Property 7: Every written case conforms to the contract shape
"""Property test for Property 7 of the Checkpoint 1 SOS-intake design.

*For any* extractor result that :func:`backend.validator.validate` accepts, the
written case satisfies the ``cases/`` contract shape: ``language`` is an enum
member, ``location_status`` is an enum member, ``people`` is an ``int`` or
``None``, ``original_text`` is a ``str`` copied verbatim from the passed-in
report text, ``summary_en`` is a non-empty ``str``, ``landmark`` is a ``str``
or ``None``, ``location`` is always ``None``, the neutral out-of-scope defaults
are present, and no underscore-prefixed key leaks into the case.

**Validates: Requirements 5.4, 5.5, 5.6, 4.7**

Pure, offline Hypothesis + pytest — no network, no Firestore.
"""

from __future__ import annotations

from typing import Any

from hypothesis import given, settings
from hypothesis import strategies as st

from backend.schema import (
    CASE_CANDIDATES,
    CASE_CURRENT_PLAN_ID,
    CASE_LANDMARK,
    CASE_LANGUAGE,
    CASE_LOCATION,
    CASE_LOCATION_STATUS,
    CASE_MERGED_INTO,
    CASE_NEEDS,
    CASE_ORIGINAL_TEXT,
    CASE_PEOPLE,
    CASE_STATUS,
    CASE_SUMMARY_EN,
    CASE_TRUST,
    Language,
    Location_Status_Enum,
)
from backend.validator import validate

# ---------------------------------------------------------------------------
# Component strategies for a varied ``extractor_output`` dict
# ---------------------------------------------------------------------------

# people: None | int | integer-valued float | numeric string, plus occasional
# invalid values (non-integer float, non-numeric string, bool) so some results
# are rejected and the "accepted => conforms" implication is exercised both
# ways.
_people = st.one_of(
    st.none(),
    st.integers(min_value=0, max_value=10_000),
    st.integers(min_value=0, max_value=1_000).map(float),  # integer-valued float
    st.integers(min_value=0, max_value=1_000).map(str),    # numeric string
    st.sampled_from([4.5, "lots", "", "  ", "n/a", True, False]),  # invalid
)

# needs: arbitrary lists mixing valid enum members, non-members, and duplicates.
_need_items = st.sampled_from(
    ["mobility", "medical", "elderly", "child", "pregnant", "banana", "x", ""]
)
_needs = st.one_of(
    st.lists(_need_items, max_size=8),
    st.none(),
    st.just("not-a-list"),
)

# landmark: None | str (and occasionally an invalid non-string to force some
# rejections).
_landmark = st.one_of(st.none(), st.text(max_size=40), st.just(123))

# language: valid members, sometimes omitted (via a sentinel dropped below),
# occasionally an invalid member.
_OMIT = object()
_language = st.one_of(
    st.sampled_from(sorted(Language)),
    st.just(_OMIT),
    st.sampled_from(["fr", "EN", ""]),  # invalid non-members
)

# location_status: valid members, sometimes omitted, occasionally invalid.
_location_status = st.one_of(
    st.sampled_from(sorted(Location_Status_Enum)),
    st.just(_OMIT),
    st.sampled_from(["pending", "LOCATED"]),  # invalid non-members
)

# summary_en: mostly a non-empty text so most results are accepted; sometimes
# empty/whitespace-only or omitted so some are rejected.
_summary = st.one_of(
    st.text(min_size=1, max_size=60).filter(lambda s: s.strip() != ""),
    st.sampled_from(["", "   ", "\n\t"]),
    st.just(_OMIT),
)


@st.composite
def _extractor_outputs(draw: st.DrawFn) -> dict[str, Any]:
    """Build a varied raw extractor_output dict, omitting sentinel fields."""
    out: dict[str, Any] = {
        CASE_PEOPLE: draw(_people),
        CASE_NEEDS: draw(_needs),
        CASE_LANDMARK: draw(_landmark),
    }

    language = draw(_language)
    if language is not _OMIT:
        out[CASE_LANGUAGE] = language

    status = draw(_location_status)
    if status is not _OMIT:
        out[CASE_LOCATION_STATUS] = status

    summary = draw(_summary)
    if summary is not _OMIT:
        out[CASE_SUMMARY_EN] = summary

    # Occasionally plant an underscore-prefixed marker (as the fake does) so the
    # "no _-prefixed key leaks" assertion is meaningfully exercised.
    if draw(st.booleans()):
        out["_source"] = "fake"

    return out


# ---------------------------------------------------------------------------
# Property 7
# ---------------------------------------------------------------------------


@settings(max_examples=200)
@given(extractor_output=_extractor_outputs(), report_text=st.text(max_size=200))
def test_accepted_case_conforms_to_contract_shape(
    extractor_output: dict[str, Any], report_text: str
) -> None:
    """Every accepted case satisfies the full ``cases/`` contract shape."""
    result = validate(extractor_output, report_text)

    if not result.ok:
        # Rejections carry no case and a reason; nothing more to assert here.
        assert result.case is None
        assert isinstance(result.reason, str) and result.reason
        return

    case = result.case
    assert case is not None

    # --- Enum-typed fields --------------------------------------------------
    assert case[CASE_LANGUAGE] in {"en", "bm", "mixed"}
    assert case[CASE_LOCATION_STATUS] in {
        "confirmed",
        "located",
        "uncertain",
        "unknown",
    }

    # --- people: int or None (bool is NOT an acceptable int here) -----------
    people = case[CASE_PEOPLE]
    assert people is None or (isinstance(people, int) and not isinstance(people, bool))

    # --- original_text: str and VERBATIM equal to the passed report text ----
    assert isinstance(case[CASE_ORIGINAL_TEXT], str)
    assert case[CASE_ORIGINAL_TEXT] == report_text

    # --- summary_en: non-empty str -----------------------------------------
    summary = case[CASE_SUMMARY_EN]
    assert isinstance(summary, str) and summary.strip() != ""

    # --- landmark: str or None ---------------------------------------------
    assert case[CASE_LANDMARK] is None or isinstance(case[CASE_LANDMARK], str)

    # --- location is always None in Checkpoint 1 ---------------------------
    assert case[CASE_LOCATION] is None

    # --- neutral out-of-scope defaults present -----------------------------
    assert case[CASE_STATUS] == "new"
    assert case[CASE_TRUST] == {"score": 0, "signals": []}
    assert case[CASE_CANDIDATES] == []
    assert case[CASE_MERGED_INTO] is None
    assert case[CASE_CURRENT_PLAN_ID] is None

    # --- no underscore-prefixed key leaked (e.g. the fake's "_source") ------
    assert "_source" not in case
    assert not any(isinstance(k, str) and k.startswith("_") for k in case)
