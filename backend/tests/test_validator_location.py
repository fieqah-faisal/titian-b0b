# Feature: checkpoint1-sos-intake, Property 10: A landmark never yields a non-null location
"""Property test for Property 10 of the Checkpoint 1 SOS-intake design.

*For any* report whose text mentions a landmark but no exact coordinates, the
case produced by :func:`backend.validator.validate` has ``landmark`` equal to
the mentioned string, ``location == None``, and ``location_status ==
"uncertain"`` when only a landmark is present; and in Checkpoint 1 no accepted
case ever carries a non-null ``location``.

The extractor interface (``extract(text) -> dict``) does **not** provide a
``location`` key and the validator never derives one from a landmark name. This
test also smuggles a ``location`` key into the raw ``extractor_output`` to
confirm the validator ignores it and still nulls ``location``.

**Validates: Requirements 6.6, 6.7, 7.1, 7.2**

Pure, offline Hypothesis + pytest — no network, no Firestore.
"""

from __future__ import annotations

from typing import Any

from hypothesis import given, settings
from hypothesis import strategies as st

from backend.schema import (
    CASE_LANDMARK,
    CASE_LANGUAGE,
    CASE_LOCATION,
    CASE_LOCATION_STATUS,
    CASE_SUMMARY_EN,
    Language,
    Location_Status_Enum,
)
from backend.validator import validate

# Sentinel for "this field is omitted from the extractor_output dict".
_OMIT = object()

# A non-empty landmark string: arbitrary text that is guaranteed to survive the
# validator's "non-None str" landmark check (any str, including whitespace, is
# a valid landmark per the contract — it just must be a string).
_landmark = st.text(min_size=1, max_size=40)

# A valid, non-empty English summary so the result is accepted (reject paths for
# summary_en are covered by Property 8, not here).
_summary = st.text(min_size=1, max_size=60).filter(lambda s: s.strip() != "")

# language: a valid enum member or omitted (both accepted; a non-member would be
# rejected and is out of scope for this property).
_language = st.one_of(st.sampled_from(sorted(Language)), st.just(_OMIT))

# location_status: omitted, or any value the validator accepts. Crucially this
# includes attempts to set it to location-confirming values; "confirmed" and
# "located" ARE valid enum members, so when the extractor explicitly supplies
# them the validator keeps them — but it still must never populate a location
# coordinate (Requirement 7.2). When location_status is omitted and only a
# landmark is present, the validator must default it to "uncertain"
# (Requirements 6.7, 7.1).
_location_status = st.one_of(
    st.just(_OMIT),
    st.sampled_from(sorted(Location_Status_Enum)),  # incl. "confirmed"/"located"
    st.just("confirmed"),
    st.just("located"),
)

# A smuggled "location" value the validator must ignore: coordinate maps, lat/lon
# dicts, strings, anything. The extractor interface never emits this key; this
# confirms the validator nulls it even if something tries to inject one.
_smuggled_location = st.one_of(
    st.just(_OMIT),
    st.none(),
    st.fixed_dictionaries({"lat": st.floats(-90, 90), "lon": st.floats(-180, 180)}),
    st.just({"lat": 3.1390, "lon": 101.6869}),
    st.text(max_size=20),
    st.lists(st.floats(-180, 180), min_size=2, max_size=2),
)


@st.composite
def _landmark_outputs(draw: st.DrawFn) -> tuple[dict[str, Any], str]:
    """Build a raw extractor_output carrying a non-empty landmark string.

    Returns the dict alongside the landmark that was planted, so the test can
    assert the accepted case echoes it verbatim.
    """
    landmark = draw(_landmark)
    out: dict[str, Any] = {
        CASE_LANDMARK: landmark,
        CASE_SUMMARY_EN: draw(_summary),
    }

    language = draw(_language)
    if language is not _OMIT:
        out[CASE_LANGUAGE] = language

    status = draw(_location_status)
    if status is not _OMIT:
        out[CASE_LOCATION_STATUS] = status

    smuggled = draw(_smuggled_location)
    if smuggled is not _OMIT:
        # The extractor contract has no "location" key; planting one here proves
        # the validator ignores/nulls it rather than passing it through.
        out[CASE_LOCATION] = smuggled

    return out, landmark


# Collect every accepted case across the whole run so the broader invariant
# (Checkpoint 1 never writes a non-null location) can be asserted over all of
# them, not just per example.
_accepted_locations: list[Any] = []


@settings(max_examples=200)
@given(data=_landmark_outputs(), report_text=st.text(max_size=200))
def test_landmark_never_yields_non_null_location(
    data: tuple[dict[str, Any], str], report_text: str
) -> None:
    """A landmark is kept, but location stays null and status stays uncertain."""
    extractor_output, landmark = data
    explicit_status = extractor_output.get(CASE_LOCATION_STATUS, _OMIT)

    result = validate(extractor_output, report_text)

    # With a string landmark and a valid non-empty summary, the result is
    # accepted (the only inputs here that could reject are covered elsewhere).
    assert result.ok, f"expected acceptance, got rejection: {result.reason!r}"
    case = result.case
    assert case is not None

    _accepted_locations.append(case[CASE_LOCATION])

    # location is ALWAYS None: never derived from a landmark name, and a
    # smuggled "location" key is ignored (Requirements 6.6, 7.2).
    assert case[CASE_LOCATION] is None

    # The landmark string is kept verbatim (Requirement 7.1).
    assert case[CASE_LANDMARK] == landmark

    # When only a landmark is present and no valid location_status was supplied,
    # location_status defaults to "uncertain" (Requirements 6.7, 7.1).
    if explicit_status is _OMIT:
        assert case[CASE_LOCATION_STATUS] == "uncertain"
    else:
        # An explicitly supplied valid status is honoured, but it still never
        # unlocks a coordinate — location remains None above.
        assert case[CASE_LOCATION_STATUS] in Location_Status_Enum


def test_no_accepted_case_ever_has_a_non_null_location() -> None:
    """Across ALL accepted results above, location is always None.

    Checkpoint 1 never writes a non-null ``location`` (Requirement 6.6). This
    runs after the property test has populated ``_accepted_locations``.
    """
    assert _accepted_locations, "expected the property test to accept some cases"
    assert all(loc is None for loc in _accepted_locations)
