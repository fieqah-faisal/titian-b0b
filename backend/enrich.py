"""Apply trust scores and duplicate links to live cases (Checkpoint 2 p4).

The Firestore-facing layer for :mod:`backend.trust` and :mod:`backend.dedup`.
Reads cases, computes the pure results, writes them back, and logs each change.
Kept separate from the pure logic so the scoring/matching stay unit-testable
offline.
"""

from __future__ import annotations

from typing import Any

from firebase_admin import firestore

from backend.dedup import find_duplicates
from backend.logging_safe import safe_log
from backend.trust import score_case

_CASES_COLLECTION = "cases"
_LOG_COLLECTION = "log"

# Cases eligible for enrichment (not terminal).
_ACTIVE_STATUSES = frozenset({"new", "needs_info", "ready", "dispatched"})


def _log(db, *, case_id: str | None, tool: str, summary: str) -> None:
    db.collection(_LOG_COLLECTION).add(
        {
            "time": firestore.SERVER_TIMESTAMP,
            "case_id": case_id,
            "actor": "agent",
            "tool": tool,
            "summary": summary,
        }
    )


def score_all_cases(db) -> int:
    """Compute and write a real trust score for every active case.

    Replaces the neutral ``{score: 0, signals: []}`` default with a computed
    ``{score, signals}`` (:func:`backend.trust.score_case`). Returns the number
    of cases scored. Logs a per-case entry.
    """
    scored = 0
    for doc in db.collection(_CASES_COLLECTION).stream():
        case = doc.to_dict() or {}
        if case.get("status") not in _ACTIVE_STATUSES:
            continue
        trust = score_case(case)
        doc.reference.update({"trust": trust, "updated_at": firestore.SERVER_TIMESTAMP})
        _log(
            db,
            case_id=doc.id,
            tool="trust",
            summary=f"Trust {trust['score']} from {len(trust['signals'])} signal(s).",
        )
        scored += 1
    safe_log("trust.scored", count=scored)
    return scored


def dedup_cases(db) -> list[tuple[str, str]]:
    """Detect duplicate active cases and link each duplicate to its canonical.

    Loads active cases oldest-first (by ``created_at``), finds duplicate pairs
    (:func:`backend.dedup.find_duplicates`), and sets ``duplicate.merged_into =
    canonical_id`` plus ``status = "closed"`` on the duplicate (it is now
    represented by the canonical). Returns the applied ``(duplicate, canonical)``
    links. Conservative: only clear same-incident matches are merged.
    """
    # Load active, not-already-merged cases oldest-first so the older case is
    # canonical.
    docs = list(
        db.collection(_CASES_COLLECTION)
        .where("status", "in", list(_ACTIVE_STATUSES))
        .stream()
    )
    cases: list[tuple[str, dict[str, Any]]] = [(d.id, d.to_dict() or {}) for d in docs]
    # Sort oldest-first by created_at when present (Firestore timestamps sort).
    cases.sort(key=lambda t: t[1].get("created_at") or 0)

    links = find_duplicates(cases)
    for dup_id, canon_id in links:
        db.collection(_CASES_COLLECTION).document(dup_id).update(
            {
                "merged_into": canon_id,
                "status": "closed",
                "updated_at": firestore.SERVER_TIMESTAMP,
            }
        )
        _log(
            db,
            case_id=dup_id,
            tool="dedup",
            summary=f"Merged into {canon_id} as a duplicate of the same incident.",
        )
    safe_log("dedup.merged", pairs=len(links))
    return links
