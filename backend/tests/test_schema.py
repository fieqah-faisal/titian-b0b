"""Unit tests for the Checkpoint 1 data contract: enums and neutral defaults.

Covers the single-source-of-truth guarantees of :mod:`backend.schema`:

* the exact enum membership of ``Needs_Enum``, ``Language``, and
  ``Location_Status_Enum`` (Requirements 5.1, 5.4 as modelled by the contract);
* the exact shape of :func:`backend.schema.neutral_defaults` — the out-of-scope
  Case fields written as "not computed yet" values (design.md Property 9,
  Requirements 6.1, 6.2, 6.3, 6.4, 6.5); and
* the freshness guarantee that each call returns an independent object with no
  shared mutable state leaking across calls.

Pure standard-library pytest, no network.
"""

from __future__ import annotations

from backend.schema import (
    Language,
    Location_Status_Enum,
    Needs_Enum,
    neutral_defaults,
)


# ---------------------------------------------------------------------------
# Enum membership
# ---------------------------------------------------------------------------


def test_needs_enum_exact_membership() -> None:
    """Needs_Enum holds exactly the five allowed need categories."""
    assert Needs_Enum == {"mobility", "medical", "elderly", "child", "pregnant"}


def test_language_enum_exact_membership() -> None:
    """Language holds exactly en, bm, and mixed."""
    assert Language == {"en", "bm", "mixed"}


def test_location_status_enum_exact_membership() -> None:
    """Location_Status_Enum holds exactly the four location states."""
    assert Location_Status_Enum == {
        "confirmed",
        "located",
        "uncertain",
        "unknown",
    }


# ---------------------------------------------------------------------------
# neutral_defaults() exact shape (design.md Property 9)
# ---------------------------------------------------------------------------


def test_neutral_defaults_exact_shape() -> None:
    """neutral_defaults() returns exactly the neutral Case defaults."""
    assert neutral_defaults() == {
        "status": "new",
        "trust": {"score": 0, "signals": []},
        "candidates": [],
        "merged_into": None,
        "current_plan_id": None,
        "location": None,
    }


# ---------------------------------------------------------------------------
# Freshness: independent objects, no shared mutable state
# ---------------------------------------------------------------------------


def test_neutral_defaults_returns_independent_objects() -> None:
    """Two calls return distinct top-level dicts and distinct nested objects."""
    first = neutral_defaults()
    second = neutral_defaults()

    assert first is not second
    assert first["trust"] is not second["trust"]
    assert first["trust"]["signals"] is not second["trust"]["signals"]
    assert first["candidates"] is not second["candidates"]


def test_mutating_trust_dict_does_not_leak_into_later_call() -> None:
    """Mutating a returned trust map leaves a later call's result pristine."""
    first = neutral_defaults()
    first["trust"]["score"] = 99
    first["trust"]["extra"] = "tampered"

    assert neutral_defaults()["trust"] == {"score": 0, "signals": []}


def test_mutating_signals_list_does_not_leak_into_later_call() -> None:
    """Appending to a returned signals list does not affect a later call."""
    first = neutral_defaults()
    first["trust"]["signals"].append("tampered")

    assert neutral_defaults()["trust"]["signals"] == []


def test_mutating_candidates_list_does_not_leak_into_later_call() -> None:
    """Appending to a returned candidates list does not affect a later call."""
    first = neutral_defaults()
    first["candidates"].append("tampered")

    assert neutral_defaults()["candidates"] == []
