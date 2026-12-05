"""The ``Validator``: the single ``cases/`` contract-enforcement point.

Both the :class:`~backend.extractor.fake.FakeExtractor` and the Gemini-backed
``Real_Extractor`` feed their raw output through this one module, so the
contract is enforced in exactly one place and the fake and real paths cannot
diverge on what reaches Firestore (Requirements 3.4, 5).

Return type
-----------
:func:`validate` is a **total, deterministic, pure function** that never
raises for bad extractor data and never performs I/O. It returns a
:class:`ValidationResult` — an immutable, easily-assertable value object with
exactly one of two shapes:

* **accepted** — ``ok is True``, ``case`` is a contract-complete Case dict,
  ``reason is None``;
* **rejected** — ``ok is False``, ``case is None``, ``reason`` is a short
  human-readable string naming why (Requirements 5.7, 5.8).

Returning a value (rather than raising) keeps the caller's control flow linear:
the processor (Task 10.1) does ``result = validate(...)`` then branches on
``result.ok`` to either run the transactional write or record a ``REJECTED``
outcome and leave ``report.processed == false``. The convenience constructors
:meth:`ValidationResult.accept` / :meth:`ValidationResult.reject` keep the two
shapes well-formed.

What this module does and does not set
--------------------------------------
On a produced Case it sets the report-derived/extracted fields (``people``,
``needs``, ``landmark``, ``language``, ``location_status``, ``summary_en``),
copies ``original_text`` **verbatim from the passed-in report text** (never
from the extractor output — Requirement 4.6), and fills the neutral
out-of-scope defaults via :func:`backend.schema.neutral_defaults`
(``status``, ``trust``, ``candidates``, ``merged_into``, ``current_plan_id``,
``location``) (Requirement 6).

It does **not** set ``report_ids``, ``case_id``, ``created_at``, or
``updated_at``: those belong to the ``Case_Writer`` and are set inside the
linking transaction (``report_ids`` from the source report id, the timestamps
as Firestore server timestamps) — Requirements 6.8, 8.1. This keeps the
transaction boundary the single authority for the link and the server clock.

The Case is assembled **from the known contract keys only** — the raw extractor
dict is never copied wholesale — so the fake's ``_source`` marker and any other
underscore-prefixed key never reach Firestore (defensively, any ``_``-prefixed
key is stripped if it somehow appears). ``location`` is always ``None`` in
Checkpoint 1: a coordinate map is never derived from text, not even from a
named landmark (Requirements 6.6, 7.1, 7.2).

Pure standard library only — no ``firebase-admin`` or ``google-genai`` imports —
so the validator stays trivially importable and testable offline.

Requirements: 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 6.7, 7.1.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from backend.schema import (
    CASE_LANDMARK,
    CASE_LANGUAGE,
    CASE_LOCATION,
    CASE_LOCATION_STATUS,
    CASE_NEEDS,
    CASE_ORIGINAL_TEXT,
    CASE_PEOPLE,
    CASE_SUMMARY_EN,
    Language,
    Location_Status_Enum,
    Needs_Enum,
    neutral_defaults,
)

# A sentinel distinct from ``None`` so "key absent" can be told apart from
# "key present and explicitly null" where that distinction matters.
_MISSING = object()


@dataclass(frozen=True, slots=True)
class ValidationResult:
    """Outcome of :func:`validate`: either an accepted Case or a rejection.

    Exactly one of the two shapes holds:

    * accepted — ``ok is True``, ``case`` is a contract-complete dict,
      ``reason is None``;
    * rejected — ``ok is False``, ``case is None``, ``reason`` is a short
      message (Requirements 5.7, 5.8).

    The instance is frozen so a caller cannot accidentally mutate the outcome;
    the contained ``case`` dict is still an ordinary mutable dict the
    ``Case_Writer`` augments with ``report_ids`` and timestamps before the
    write.
    """

    ok: bool
    case: dict[str, Any] | None = None
    reason: str | None = None

    @classmethod
    def accept(cls, case: dict[str, Any]) -> "ValidationResult":
        """Build an accepted result wrapping a contract-complete ``case``."""
        return cls(ok=True, case=case, reason=None)

    @classmethod
    def reject(cls, reason: str) -> "ValidationResult":
        """Build a rejected result carrying a short human-readable ``reason``."""
        return cls(ok=False, case=None, reason=reason)


# ---------------------------------------------------------------------------
# Field-level repair / validation helpers (pure)
# ---------------------------------------------------------------------------


def _coerce_people(value: Any) -> tuple[bool, int | None]:
    """Coerce an extractor ``people`` value toward ``int | None``.

    Returns ``(ok, coerced)``. ``people`` is salvageable when it is ``None``
    (kept as ``None``), a ``bool``-free integer, or an integer-valued number or
    numeric string (``4``, ``4.0``, ``"4"``, ``" 4 "``). A present, non-null
    value that is not integer-valued or not numeric at all is **not**
    salvageable and yields ``(False, None)`` so the caller can REJECT
    (Requirement 5.5). ``bool`` is rejected: ``True``/``False`` are not a head
    count even though Python treats them as ``int``.
    """
    if value is None:
        return True, None
    # Reject bool explicitly: isinstance(True, int) is True in Python.
    if isinstance(value, bool):
        return False, None
    if isinstance(value, int):
        return True, value
    if isinstance(value, float):
        # Only integer-valued floats (4.0) coerce; 4.5 / NaN / inf do not.
        if value.is_integer():
            return True, int(value)
        return False, None
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return False, None
        try:
            as_float = float(stripped)
        except (ValueError, TypeError):
            return False, None
        if as_float.is_integer():
            return True, int(as_float)
        return False, None
    return False, None


def _repair_needs(value: Any) -> list[str]:
    """Repair a ``needs`` value to a deduped subset of the Needs_Enum.

    * Missing or not-a-list -> ``[]`` (Requirement 5.2/5.3 repair fallback).
    * Drop every value that is not a Needs_Enum member (Requirement 5.2).
    * Deduplicate, preserving first-seen order (Requirement 5.3).

    This is a total repair: ``needs`` never causes a rejection.
    """
    if not isinstance(value, list):
        return []
    seen: set[str] = set()
    repaired: list[str] = []
    for item in value:
        if item in Needs_Enum and item not in seen:
            seen.add(item)
            repaired.append(item)
    return repaired


# ---------------------------------------------------------------------------
# The single entry point
# ---------------------------------------------------------------------------


def validate(extractor_output: dict, report_text: str) -> ValidationResult:
    """Enforce the ``cases/`` contract on one extractor result.

    Consumes the raw ``extractor_output`` dict plus the source ``report_text``
    and returns a :class:`ValidationResult` that is either an accepted,
    contract-complete Case dict or a rejection (Requirement 5). Pure and
    deterministic: no I/O, no randomness, never raises for bad extractor data.

    ``report_text`` is the authority for ``original_text`` — it is copied
    byte-for-byte and the extractor's own ``original_text`` (if any) is ignored
    (Requirement 4.6).

    Repair operations (salvageable -> continue toward a write, Requirement 5.6):

    * ``needs`` — drop non-members, dedupe preserving first-seen order, missing
      or not-a-list -> ``[]`` (Requirements 5.1, 5.2, 5.3).
    * ``people`` — coerce an integer-valued number/string to ``int``; keep
      ``None``; a present non-null uncoercible value REJECTs (Requirement 5.5).
    * ``landmark`` present -> keep it but force ``location = None`` and, when no
      valid ``location_status`` was given, ``location_status = "uncertain"``; a
      coordinate is never derived from a landmark (Requirements 6.7, 7.1, 7.2).
    * ``location_status`` — a valid enum member is kept; absent-with-landmark ->
      ``"uncertain"``; absent-without-landmark -> ``"unknown"``; present but a
      non-member -> REJECT.
    * ``language`` — a valid enum member is kept; absent -> last-resort
      ``"mixed"``; present but a non-member -> REJECT.

    Reject conditions (no case; caller leaves ``report.processed == false`` and
    records a rejected outcome, Requirements 5.7, 5.8):

    * ``summary_en`` missing, not a string, or empty/whitespace-only;
    * ``language`` or ``location_status`` present but not an enum member;
    * ``people`` present, non-null, and uncoercible to an integer.

    On success the Case is built from the known contract keys only (the raw
    dict is never copied, so ``_source`` / any ``_``-prefixed key is dropped),
    with the neutral defaults filled and ``location`` always ``None``.
    ``report_ids``, ``case_id``, ``created_at``, and ``updated_at`` are left to
    the ``Case_Writer`` transaction (Requirements 6.8, 8.1).
    """
    # Guard the top-level shape: a non-dict result cannot be coerced to the
    # contract (Requirement 5.7 "cannot be coerced to the cases/ contract").
    if not isinstance(extractor_output, dict):
        return ValidationResult.reject(
            "extractor result is not a dict and cannot be coerced to the cases/ contract"
        )

    # --- summary_en: must be a non-empty, non-whitespace string -------------
    summary = extractor_output.get(CASE_SUMMARY_EN, _MISSING)
    if summary is _MISSING:
        return ValidationResult.reject("summary_en is missing")
    if not isinstance(summary, str):
        return ValidationResult.reject("summary_en is not a string")
    if not summary.strip():
        return ValidationResult.reject("summary_en is empty or whitespace-only")

    # --- people: None, or coercible to an integer; else reject --------------
    people_ok, people = _coerce_people(extractor_output.get(CASE_PEOPLE, None))
    if not people_ok:
        return ValidationResult.reject(
            "people is present and non-null but cannot be coerced to an integer"
        )

    # --- needs: total repair to a deduped subset of the enum ----------------
    needs = _repair_needs(extractor_output.get(CASE_NEEDS, _MISSING))

    # --- landmark: a string is kept; None/absent -> None --------------------
    raw_landmark = extractor_output.get(CASE_LANDMARK, None)
    if raw_landmark is None:
        landmark: str | None = None
    elif isinstance(raw_landmark, str):
        landmark = raw_landmark
    else:
        # A non-string, non-null landmark does not conform to its contract type
        # and is not meaningfully coercible; reject (Requirement 5.5).
        return ValidationResult.reject("landmark is present but is not a string")
    has_landmark = landmark is not None

    # --- language: valid member kept; absent -> "mixed"; non-member reject --
    raw_language = extractor_output.get(CASE_LANGUAGE, _MISSING)
    if raw_language is _MISSING or raw_language is None:
        language = "mixed"  # last-resort default (Requirement 5.6)
    elif raw_language in Language:
        language = raw_language
    else:
        return ValidationResult.reject(
            f"language {raw_language!r} is not one of {sorted(Language)}"
        )

    # --- location_status: valid member kept; else landmark-aware default ----
    raw_status = extractor_output.get(CASE_LOCATION_STATUS, _MISSING)
    if raw_status is _MISSING or raw_status is None:
        # Absent: "uncertain" when only a landmark is present (Requirements
        # 6.7, 7.1), otherwise "unknown".
        location_status = "uncertain" if has_landmark else "unknown"
    elif raw_status in Location_Status_Enum:
        location_status = raw_status
    else:
        return ValidationResult.reject(
            f"location_status {raw_status!r} is not one of "
            f"{sorted(Location_Status_Enum)}"
        )

    # A landmark never yields a confirmed/located position: if only a landmark
    # drove us here with no explicit valid status, it is already "uncertain"
    # above. ``location`` is forced to None below via neutral_defaults
    # regardless (Requirements 6.6, 7.1, 7.2).

    # --- Build the Case from KNOWN CONTRACT KEYS ONLY -----------------------
    # Never copy the raw extractor dict, so ``_source`` / any ``_``-prefixed
    # marker is naturally dropped. Start from the neutral defaults (which set
    # location = None) and layer the validated extracted fields on top.
    case: dict[str, Any] = neutral_defaults()
    case[CASE_PEOPLE] = people
    case[CASE_NEEDS] = needs
    case[CASE_LANDMARK] = landmark
    case[CASE_LANGUAGE] = language
    case[CASE_LOCATION_STATUS] = location_status
    case[CASE_SUMMARY_EN] = summary
    # original_text comes from the passed-in report text VERBATIM, never from
    # the extractor output (Requirement 4.6).
    case[CASE_ORIGINAL_TEXT] = report_text
    # location is always None in Checkpoint 1 (Requirements 6.6, 7.1, 7.2);
    # neutral_defaults() already set it, but assert the invariant defensively.
    case[CASE_LOCATION] = None

    # Defensive strip: drop any underscore-prefixed key should one ever appear
    # (e.g. the fake's ``_source``). The build above never adds one, but this
    # guarantees no such key can reach the writer regardless of future changes.
    for key in [k for k in case if isinstance(k, str) and k.startswith("_")]:
        del case[key]

    return ValidationResult.accept(case)
