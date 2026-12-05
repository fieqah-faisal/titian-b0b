# Feature: checkpoint1-sos-intake, Property 5: Undetermined fields become null, never invented
"""Property 5 — undetermined optional fields become null, never invented.

*For any* extractor result in which an optional field (``people``,
``landmark``) is absent (key omitted) or explicitly ``None``, the accepted
case sets that field to ``None`` rather than an inferred, default, or invented
value. The complement also holds: when ``people`` / ``landmark`` ARE provided
with valid values, they are preserved verbatim — so the null rule is specific
to undetermined inputs, not a blanket nulling of optional fields.

Validates: Requirements 4.8
"""

from __future__ import annotations

from hypothesis import assume, given, settings
from hypothesis import strategies as st

from backend.schema import (
    CASE_LANDMARK,
    CASE_LANGUAGE,
    CASE_PEOPLE,
    CASE_SUMMARY_EN,
    Language,
)
from backend.validator import validate

_LANGUAGES = sorted(Language)

# Non-empty, non-whitespace summary so the result is accepted (summary_en is
# the only mandatory accept gate we care about here). Appending a literal
# non-space char guarantees a non-whitespace core regardless of what text()
# draws.
_summary = st.text(min_size=0, max_size=40).map(lambda s: s + "x")

# Either omit language (validator defaults to "mixed") or supply a valid
# member; never an invalid one, so language can't be the reason for rejection.
_language = st.one_of(st.none(), st.sampled_from(_LANGUAGES))

# How an OPTIONAL field is made "undetermined": either omit the key entirely
# or present it explicitly as None. Both must yield a null stored value.
_ABSENT = "absent"
_EXPLICIT_NONE = "explicit_none"
_undetermined_mode = st.sampled_from([_ABSENT, _EXPLICIT_NONE])

# Valid provided values (the "preserved" complement).
_valid_people = st.integers(min_value=0, max_value=10_000)
_valid_landmark = st.text(min_size=1, max_size=40)


def _place(output: dict, key: str, mode: str) -> None:
    """Apply an undetermined mode for ``key`` onto ``output`` in place."""
    if mode == _ABSENT:
        output.pop(key, None)  # ensure the key is omitted
    else:  # _EXPLICIT_NONE
        output[key] = None


@settings(max_examples=200)
@given(
    people_mode=_undetermined_mode,
    landmark_mode=_undetermined_mode,
    summary=_summary,
    language=_language,
)
def test_undetermined_optional_fields_become_null_never_invented(
    people_mode, landmark_mode, summary, language
):
    output: dict = {CASE_SUMMARY_EN: summary}
    if language is not None:
        output[CASE_LANGUAGE] = language
    _place(output, CASE_PEOPLE, people_mode)
    _place(output, CASE_LANDMARK, landmark_mode)

    result = validate(output, "some report text")

    # With a non-empty summary and a valid/omitted language and no provided
    # optional values, acceptance is the norm; skip any unrelated rejection.
    assume(result.ok)

    # people was absent/None in the input -> stored people must be None,
    # never a fabricated head count.
    assert result.case[CASE_PEOPLE] is None, (
        f"undetermined people ({people_mode}) was invented as "
        f"{result.case[CASE_PEOPLE]!r} instead of None"
    )
    # landmark was absent/None in the input -> stored landmark must be None,
    # never a fabricated string.
    assert result.case[CASE_LANDMARK] is None, (
        f"undetermined landmark ({landmark_mode}) was invented as "
        f"{result.case[CASE_LANDMARK]!r} instead of None"
    )


@settings(max_examples=200)
@given(
    people=_valid_people,
    landmark=_valid_landmark,
    summary=_summary,
    language=_language,
)
def test_provided_optional_fields_are_preserved_not_nulled(
    people, landmark, summary, language
):
    """Complement: valid provided optional values survive unchanged.

    This guards against a buggy "always null the optional fields" shortcut —
    the null rule must apply ONLY to undetermined inputs.
    """
    output: dict = {
        CASE_SUMMARY_EN: summary,
        CASE_PEOPLE: people,
        CASE_LANDMARK: landmark,
    }
    if language is not None:
        output[CASE_LANGUAGE] = language

    result = validate(output, "some report text")

    assume(result.ok)

    assert result.case[CASE_PEOPLE] == people, (
        f"provided people {people!r} was not preserved; got "
        f"{result.case[CASE_PEOPLE]!r}"
    )
    assert result.case[CASE_LANDMARK] == landmark, (
        f"provided landmark {landmark!r} was not preserved; got "
        f"{result.case[CASE_LANDMARK]!r}"
    )
