"""Trust scoring: turn case signals into a score with labelled reasons.

Checkpoint 2 priority 4a. Every case currently carries the neutral default
``trust: {score: 0, signals: []}``. This module computes a real, explainable
trust score from signals that are **actually present on the case** — no faked
results (AGENTS.md: "Never hardcode or fake agent results").

Contract (``cases/.trust``): ``{score: number, signals: array of {label,
effect: "+" | "-"}}``. We produce a score in the range [0, 1] plus the list of
signals that moved it, each with a human-readable ``label`` and an ``effect`` of
``"+"`` (raises trust) or ``"-"`` (lowers it). The dashboard can show the
signals as the "why" behind the score.

The scoring is deliberately simple and transparent — it reflects completeness
and corroboration of the report, which is honest for a hackathon demo, and each
signal maps to a concrete fact about the case, not a black box.

Pure logic over a case dict: no Firestore or Gemini imports.
"""

from __future__ import annotations

from typing import Any

# Signal weights. Positive raises trust, negative lowers it. Kept small and
# transparent; the final score is clamped to [0, 1].
_BASE = 0.5  # a report with nothing notable sits mid-scale, not at zero

_SIGNALS = {
    # label -> (effect, weight)
    "specific_people_count": ("+", 0.12),      # a concrete number of people
    "named_landmark": ("+", 0.10),             # mentions a place we can locate
    "landmark_matched": ("+", 0.12),           # landmark matched to real candidates
    "location_confirmed": ("+", 0.20),         # a human confirmed the coordinate
    "clear_needs": ("+", 0.10),                # at least one concrete need
    "multiple_reports": ("+", 0.15),           # corroborated by >1 report
    "very_short_text": ("-", 0.10),            # too little detail to trust fully
    "no_needs": ("-", 0.08),                   # no need stated
    "no_location_signal": ("-", 0.12),         # neither landmark nor location
}


def score_case(case: dict[str, Any]) -> dict[str, Any]:
    """Return a ``{score, signals}`` trust map computed from the case.

    Evaluates each signal against the case fields and sums the weighted
    contributions onto a base of 0.5, clamped to [0, 1]. ``signals`` lists only
    the signals that actually fired, each ``{label, effect}`` per the contract.
    Deterministic and side-effect-free.
    """
    fired: list[str] = []

    people = case.get("people")
    needs = case.get("needs") or []
    landmark = case.get("landmark")
    candidates = case.get("candidates") or []
    location = case.get("location")
    location_status = case.get("location_status")
    original_text = case.get("original_text") or ""
    report_ids = case.get("report_ids") or []

    # Positive signals.
    if isinstance(people, int) and people > 0:
        fired.append("specific_people_count")
    if isinstance(landmark, str) and landmark.strip():
        fired.append("named_landmark")
    if candidates:
        fired.append("landmark_matched")
    if location_status == "confirmed" and isinstance(location, dict):
        fired.append("location_confirmed")
    if needs:
        fired.append("clear_needs")
    if len(report_ids) > 1:
        fired.append("multiple_reports")

    # Negative signals.
    if len(original_text.strip()) < 15:
        fired.append("very_short_text")
    if not needs:
        fired.append("no_needs")
    if not landmark and not (isinstance(location, dict)) and not candidates:
        fired.append("no_location_signal")

    score = _BASE
    signals: list[dict[str, str]] = []
    for label in fired:
        effect, weight = _SIGNALS[label]
        score += weight if effect == "+" else -weight
        signals.append({"label": label, "effect": effect})

    # Clamp to [0, 1] and round for a clean dashboard value.
    score = max(0.0, min(1.0, score))
    return {"score": round(score, 2), "signals": signals}
