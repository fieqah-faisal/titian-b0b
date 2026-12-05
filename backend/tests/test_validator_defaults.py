# Feature: checkpoint1-sos-intake, Property 9: Out-of-scope fields carry neutral defaults
"""Property 9 — out-of-scope fields carry neutral defaults.

*For any* accepted case, ``status == "new"``, ``trust == {score: 0,
signals: []}``, ``candidates == []``, ``merged_into is None``, and
``current_plan_id is None``. These neutral defaults are written verbatim for
every accepted case regardless of what the extractor produced for the
in-scope fields (people / needs / landmark / language / location_status).

The second half of the property guards against a subtle shared-mutable-state
bug: because ``trust`` holds a nested dict with its own ``signals`` list and
``candidates`` holds a list, a buggy implementation that returned the *same*
mutable objects across calls would let a mutation of one accepted case leak
into a later ``validate()`` result. Mutating an accepted case's ``trust`` and
``candidates`` must leave a fresh ``validate()`` call's defaults pristine.

Validates: Requirements 6.1, 6.2, 6.3, 6.4, 6.5
"""

from __future__ import annotations

from hypothesis import assume, given, settings
from hypothesis import strategies as st

from backend.schema import (
    CASE_CANDIDATES,
    CASE_CURRENT_PLAN_ID,
    CASE_LANDMARK,
    CASE_LANGUAGE,
    CASE_LOCATION_STATUS,
    CASE_MERGED_INTO,
    CASE_NEEDS,
    CASE_PEOPLE,
    CASE_STATUS,
    CASE_SUMMARY_EN,
    CASE_TRUST,
    Language,
    Location_Status_Enum,
    Needs_Enum,
)
from backend.validator import validate

# Deterministic pools drawn from the contract enums.
_NEEDS_MEMBERS = sorted(Needs_Enum)
_LANGUAGES = sorted(Language)
_LOCATION_STATUSES = sorted(Location_Status_Enum)

# A single ``needs`` element: a valid member or arbitrary noise (non-members
# are repaired away, so they never affect acceptance here).
_needs_element = st.one_of(
    st.sampled_from(_NEEDS_MEMBERS),
    st.text(max_size=12),
)

# ``people``: None, or an integer-valued value the validator accepts (plain
# int, integer-valued float, or integer-valued numeric string). Non-integer
# or bool values could cause a rejection, which ``assume`` simply skips.
_people = st.one_of(
    st.none(),
    st.integers(min_value=-5, max_value=500),
    st.integers(min_value=0, max_value=50).map(float),
    st.integers(min_value=0, max_value=50).map(str),
)

# ``landmark``: None or an arbitrary string (a string is kept verbatim).
_landmark = st.one_of(st.none(), st.text(max_size=30))


def _assert_neutral_defaults(case: dict) -> None:
    """Assert the five neutral out-of-scope defaults are present and exact."""
    assert case[CASE_STATUS] == "new", f"status was {case[CASE_STATUS]!r}"
    assert case[CASE_TRUST] == {"score": 0, "signals": []}, (
        f"trust was {case[CASE_TRUST]!r}"
    )
    assert case[CASE_CANDIDATES] == [], f"candidates was {case[CASE_CANDIDATES]!r}"
    assert case[CASE_MERGED_INTO] is None, (
        f"merged_into was {case[CASE_MERGED_INTO]!r}"
    )
    assert case[CASE_CURRENT_PLAN_ID] is None, (
        f"current_plan_id was {case[CASE_CURRENT_PLAN_ID]!r}"
    )


@settings(max_examples=200)
@given(
    people=_people,
    needs=st.lists(_needs_element, max_size=10),
    landmark=_landmark,
    # Omit language/location_status (validator defaults) or supply a valid
    # member; never an invalid one, so the in-scope fields never drive a
    # rejection and acceptance is the norm.
    language=st.one_of(st.none(), st.sampled_from(_LANGUAGES)),
    location_status=st.one_of(st.none(), st.sampled_from(_LOCATION_STATUSES)),
    # Non-empty, non-whitespace summary so the result is generally accepted.
    summary=st.text(min_size=1, max_size=40).map(lambda s: s + "x"),
    # Raw SOS text is arbitrary and treated strictly as data.
    report_text=st.text(max_size=80),
)
def test_out_of_scope_fields_carry_neutral_defaults(
    people, needs, landmark, language, location_status, summary, report_text
):
    output: dict = {CASE_SUMMARY_EN: summary, CASE_NEEDS: needs, CASE_PEOPLE: people}
    if landmark is not None:
        output[CASE_LANDMARK] = landmark
    if language is not None:
        output[CASE_LANGUAGE] = language
    if location_status is not None:
        output[CASE_LOCATION_STATUS] = location_status

    result = validate(output, report_text)

    # The neutral-defaults invariant only applies to accepted cases; a rare
    # unrelated rejection is simply skipped.
    assume(result.ok)

    _assert_neutral_defaults(result.case)


@settings(max_examples=100)
@given(
    needs=st.lists(_needs_element, max_size=10),
    landmark=_landmark,
    language=st.one_of(st.none(), st.sampled_from(_LANGUAGES)),
    summary=st.text(min_size=1, max_size=40).map(lambda s: s + "x"),
    report_text=st.text(max_size=80),
)
def test_neutral_defaults_are_independent_per_result(
    needs, landmark, language, summary, report_text
):
    """Mutating one accepted case must not leak into a fresh validate() call.

    Guards against shared mutable state leaking through the validator: the
    nested ``trust`` map (and its ``signals`` list) and the ``candidates`` list
    must be fresh per call, so a mutation here cannot be observed by a later
    independent ``validate()`` on equivalent input.
    """
    output: dict = {CASE_SUMMARY_EN: summary, CASE_NEEDS: needs}
    if landmark is not None:
        output[CASE_LANDMARK] = landmark
    if language is not None:
        output[CASE_LANGUAGE] = language

    first = validate(output, report_text)
    assume(first.ok)

    # Sanity: the first result starts pristine.
    _assert_neutral_defaults(first.case)

    # Mutate the first accepted case's nested mutable defaults aggressively.
    first.case[CASE_TRUST]["score"] = 999
    first.case[CASE_TRUST]["signals"].append("tampered")
    first.case[CASE_CANDIDATES].append({"spurious": True})
    first.case[CASE_STATUS] = "mutated"
    first.case[CASE_MERGED_INTO] = "other-case"
    first.case[CASE_CURRENT_PLAN_ID] = "plan-1"

    # A fresh validate() on an equivalent (independently built) input must
    # observe pristine defaults — no leakage through shared mutable state.
    second = validate(dict(output), report_text)
    assume(second.ok)
    _assert_neutral_defaults(second.case)

    # The two cases must not share the nested mutable objects either.
    assert second.case[CASE_TRUST] is not first.case[CASE_TRUST]
    assert second.case[CASE_CANDIDATES] is not first.case[CASE_CANDIDATES]
    assert second.case[CASE_TRUST]["signals"] is not first.case[CASE_TRUST]["signals"]
