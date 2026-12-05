"""Shared ``cases/`` and ``reports/`` contract: field names, enums, defaults.

This module is the single source of truth for the field-name constants and the
allowed enum values of the Checkpoint 1 data contract (the AGENTS.md contract,
reproduced in ``design.md``'s Data Models section). Every other backend module
imports from here instead of hard-coding string literals, so a contract field
name or enum value is spelled in exactly one place.

Design notes:

* Enums are modelled as :class:`frozenset` constants holding the *exact* string
  values written to Firestore. Membership testing is O(1) (``value in
  NEEDS_ENUM``), which is precisely what the validator does when it drops
  non-member ``needs`` entries and checks ``language`` / ``location_status``.
  Keeping the values as plain strings (rather than ``enum.Enum`` members) means
  the constants *are* the contract values and need no ``.value`` unwrapping at
  the write boundary.
* Pure standard library only — no ``firebase-admin`` or ``google-genai``
  imports — so this module stays trivially importable and testable offline.

Requirements: 5.1, 5.4, 6.1, 6.2, 6.3, 6.4, 6.5, 6.6.
"""

from __future__ import annotations

from typing import Any

# ---------------------------------------------------------------------------
# Enums (frozenset constants of the exact contract string values)
# ---------------------------------------------------------------------------

#: Allowed members of a Case ``needs`` array (Needs_Enum). Requirement 5.1.
Needs_Enum: frozenset[str] = frozenset(
    {"mobility", "medical", "elderly", "child", "pregnant"}
)

#: Allowed values of a Case ``language`` field. Requirement 5.4.
Language: frozenset[str] = frozenset({"en", "bm", "mixed"})

#: Allowed values of a Case ``location_status`` field (Location_Status_Enum).
#: Requirement 5.4.
Location_Status_Enum: frozenset[str] = frozenset(
    {"confirmed", "located", "uncertain", "unknown"}
)

# ---------------------------------------------------------------------------
# reports/{auto-id} field-name constants
# ---------------------------------------------------------------------------
# The processed subset Checkpoint 1 reads/writes plus the full contract set so
# other modules never spell a report field name as a bare literal.

REPORT_SOURCE = "source"              # ingestion channel; C1 processes "paste"
REPORT_TEXT = "text"                  # raw SOS text; treated strictly as data
REPORT_PROCESSED = "processed"        # false until a case is linked
REPORT_CASE_ID = "case_id"            # linked Case's Firestore auto-id | null
REPORT_RECEIVED_AT = "received_at"    # ingestion timestamp
REPORT_IMAGE_B64 = "image_b64"        # screenshot payload (out of scope in C1)
REPORT_LOCATION = "location"          # reporter-supplied location (if any)
REPORT_CHAT_ID = "chat_id"            # originating chat (Telegram, out of scope)
REPORT_SENDER_HASH = "sender_hash"    # hashed sender id (out of scope in C1)

# ---------------------------------------------------------------------------
# cases/{auto-id} field-name constants
# ---------------------------------------------------------------------------
# A Case has NO case_id field of its own: its case_id is its Firestore auto-id.
# The link is case.report_ids == [reportId] together with report.case_id and
# report.processed == true.

CASE_REPORT_IDS = "report_ids"            # [reportId] exactly (Requirement 8.1)
CASE_PEOPLE = "people"                    # int | null
CASE_NEEDS = "needs"                      # subset of Needs_Enum, deduped
CASE_LANDMARK = "landmark"                # string | null
CASE_LOCATION = "location"                # map | null; always null in C1
CASE_LOCATION_STATUS = "location_status"  # Location_Status_Enum member
CASE_LANGUAGE = "language"                # Language member
CASE_SUMMARY_EN = "summary_en"            # non-empty English summary
CASE_ORIGINAL_TEXT = "original_text"      # report.text byte-for-byte
CASE_STATUS = "status"                    # "new" (neutral default)
CASE_TRUST = "trust"                      # {score: 0, signals: []} (neutral)
CASE_CANDIDATES = "candidates"            # [] (neutral default)
CASE_MERGED_INTO = "merged_into"          # null (neutral default)
CASE_CURRENT_PLAN_ID = "current_plan_id"  # null (neutral default)
CASE_CHAT_ID = "chat_id"                  # originating chat reference (if any)
CASE_DISPATCHED_AT = "dispatched_at"      # dispatch timestamp (out of scope)
CASE_CREATED_AT = "created_at"            # Firestore server timestamp
CASE_UPDATED_AT = "updated_at"            # Firestore server timestamp


def neutral_defaults() -> dict[str, Any]:
    """Return a fresh dict of the neutral contract-complete Case defaults.

    These are the out-of-scope fields written as values that are clearly "not
    computed yet," never faked results (Requirement 6):

    * ``status`` = ``"new"`` (Requirement 6.1)
    * ``trust`` = ``{"score": 0, "signals": []}`` (Requirement 6.2)
    * ``candidates`` = ``[]`` (Requirement 6.3)
    * ``merged_into`` = ``None`` (Requirement 6.4)
    * ``current_plan_id`` = ``None`` (Requirement 6.5)
    * ``location`` = ``None`` — never derived from a landmark (Requirement 6.6)

    The ``location_status`` default of ``"uncertain"`` for the landmark-only
    case is applied by the validator (Requirements 6.7, 7.1), not here, because
    it depends on what the extractor produced.

    A brand-new dict is built on every call, and the nested ``trust`` map (with
    its own fresh ``signals`` list) and the ``candidates`` list are fresh too,
    so callers can mutate the result without leaking state into later calls or
    into any shared module-level default.
    """
    return {
        CASE_STATUS: "new",
        CASE_TRUST: {"score": 0, "signals": []},
        CASE_CANDIDATES: [],
        CASE_MERGED_INTO: None,
        CASE_CURRENT_PLAN_ID: None,
        CASE_LOCATION: None,
    }
