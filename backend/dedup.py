"""Duplicate detection: flag cases describing the same incident.

Checkpoint 2 priority 4b. Coordinators (and the Telegram bot) can produce two
reports for one real incident — e.g. two people messaging about the same surau.
This module finds likely duplicates among open cases and marks the newer one as
``merged_into`` the older (canonical) one, so the dashboard shows a single case.

Contract (``cases/``): ``merged_into: string | null`` — the id of the case this
one was merged into (null when standalone). We never delete a case; merging is
a soft link, reversible by a human.

Matching is a transparent similarity over fields that genuinely indicate the
same incident:

* same (or overlapping) **landmark** text, OR overlapping **candidate** places;
* overlapping **needs**;
* comparable **people** count (within a small tolerance).

A match requires the landmark/location signal to agree AND at least one of
needs/people to corroborate, so unrelated cases at different places are never
merged. This is intentionally conservative — a false merge hides a real victim,
which is worse than a missed merge.

Pure logic over case dicts plus an ordering key; no Firestore imports. The
caller supplies the candidate cases and persists the ``merged_into`` link.
"""

from __future__ import annotations

from typing import Any


def _norm(s: Any) -> str:
    return str(s).strip().lower() if s is not None else ""


def _candidate_names(case: dict[str, Any]) -> set[str]:
    return {_norm(c.get("name")) for c in (case.get("candidates") or []) if c.get("name")}


def _location_agrees(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """True iff two cases point at the same place by landmark or candidates."""
    la, lb = _norm(a.get("landmark")), _norm(b.get("landmark"))
    if la and lb and (la == lb or la in lb or lb in la):
        return True
    # Overlapping matched candidate places also indicate the same location.
    return bool(_candidate_names(a) & _candidate_names(b))


def _needs_overlap(a: dict[str, Any], b: dict[str, Any]) -> bool:
    return bool(set(a.get("needs") or []) & set(b.get("needs") or []))


def _people_comparable(a: dict[str, Any], b: dict[str, Any], tol: int = 2) -> bool:
    pa, pb = a.get("people"), b.get("people")
    if not isinstance(pa, int) or not isinstance(pb, int):
        return False
    return abs(pa - pb) <= tol


def is_duplicate(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """True iff cases ``a`` and ``b`` likely describe the same incident.

    Requires location agreement AND at least one corroborating signal
    (overlapping needs or comparable people count). Conservative by design.
    """
    if not _location_agrees(a, b):
        return False
    return _needs_overlap(a, b) or _people_comparable(a, b)


def find_duplicates(
    cases: list[tuple[str, dict[str, Any]]]
) -> list[tuple[str, str]]:
    """Return ``(duplicate_id, canonical_id)`` pairs among the given cases.

    ``cases`` is a list of ``(case_id, case)`` tuples. The caller should pass
    them oldest-first (e.g. ordered by ``created_at``) so the **older** case is
    treated as canonical and the newer one is the duplicate. Each case is merged
    into at most one canonical; already-merged cases are skipped as canonicals.

    Returns the links to apply: for each pair, set
    ``duplicate.merged_into = canonical_id``.
    """
    links: list[tuple[str, str]] = []
    merged: set[str] = set()

    for i in range(len(cases)):
        canon_id, canon = cases[i]
        if canon_id in merged:
            continue  # a duplicate itself can't be a canonical
        if canon.get("merged_into"):
            continue  # already merged elsewhere
        for j in range(i + 1, len(cases)):
            dup_id, dup = cases[j]
            if dup_id in merged or dup.get("merged_into"):
                continue
            if is_duplicate(canon, dup):
                links.append((dup_id, canon_id))
                merged.add(dup_id)
    return links
