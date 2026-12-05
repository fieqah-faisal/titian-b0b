# Feature: checkpoint1-sos-intake, Property 6: Validated needs is a duplicate-free subset of the enum
"""Property 6 — validated ``needs`` is a duplicate-free subset of Needs_Enum.

*For any* extractor ``needs`` array containing arbitrary strings (non-members,
duplicates, or valid members in any order), an accepted case's ``needs``
contains only Needs_Enum members with each member appearing at most once
(order-insensitive subset, no duplicates).

Validates: Requirements 5.1, 5.2, 5.3
"""

from __future__ import annotations

from hypothesis import assume, given, settings
from hypothesis import strategies as st

from backend.schema import (
    CASE_LANGUAGE,
    CASE_NEEDS,
    CASE_SUMMARY_EN,
    Language,
    Needs_Enum,
)
from backend.validator import validate

# Draw valid Needs_Enum members (repeats possible across draws) and arbitrary
# non-member strings. Sorting the enum gives Hypothesis a deterministic pool.
_ENUM_MEMBERS = sorted(Needs_Enum)
_LANGUAGES = sorted(Language)

# A single ``needs`` element: either a valid enum member or any other string.
# ``st.text()`` can itself produce an enum member, which is fine — it only adds
# more "valid member" coverage; duplicates and ordering come from st.lists.
_needs_element = st.one_of(
    st.sampled_from(_ENUM_MEMBERS),
    st.text(max_size=12),
)


@settings(max_examples=200)
@given(
    needs=st.lists(_needs_element, max_size=12),
    # Non-empty summary so acceptance is the norm; include trailing/leading
    # content via a printable text strategy but require a non-whitespace core.
    summary=st.text(min_size=1, max_size=40).map(lambda s: s + "x"),
    # Either omit language (None -> validator defaults to "mixed") or supply a
    # valid member; never supply an invalid one, so needs is the only variable
    # that could matter to acceptance here.
    language=st.one_of(st.none(), st.sampled_from(_LANGUAGES)),
)
def test_validated_needs_is_dedup_free_subset_of_enum(needs, summary, language):
    output: dict = {CASE_SUMMARY_EN: summary, CASE_NEEDS: needs}
    if language is not None:
        output[CASE_LANGUAGE] = language

    result = validate(output, "some report text")

    # Keep the needs invariant only on accepted cases. With a non-empty
    # summary and a valid/omitted language, acceptance is the norm; a rare
    # rejection (unrelated reason) is simply skipped.
    assume(result.ok)

    stored_needs = result.case[CASE_NEEDS]

    # Only Needs_Enum members survive (order-insensitive subset).
    assert set(stored_needs) <= Needs_Enum, (
        f"stored needs {stored_needs!r} is not a subset of {sorted(Needs_Enum)}"
    )
    # No duplicates.
    assert len(stored_needs) == len(set(stored_needs)), (
        f"stored needs {stored_needs!r} contains duplicates"
    )
    # Every stored member must have come from the input (nothing invented).
    assert set(stored_needs) <= set(needs), (
        f"stored needs {stored_needs!r} introduced members absent from input {needs!r}"
    )
