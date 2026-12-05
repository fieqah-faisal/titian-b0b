"""Tests for backend.trust.score_case — explainable trust scoring."""

from __future__ import annotations

from backend.trust import score_case


def _rich_case(**overrides):
    case = {
        "people": 4,
        "needs": ["mobility"],
        "landmark": "surau",
        "candidates": [{"name": "Surau Al-Amin", "lat": 3.0, "lon": 101.0}],
        "location": None,
        "location_status": "located",
        "original_text": "Kami 4 orang belakang surau, mak tak boleh jalan",
        "report_ids": ["r1"],
    }
    case.update(overrides)
    return case


def test_score_in_range():
    assert 0.0 <= score_case(_rich_case())["score"] <= 1.0


def test_signals_have_contract_shape():
    trust = score_case(_rich_case())
    assert isinstance(trust["signals"], list)
    for s in trust["signals"]:
        assert set(s.keys()) == {"label", "effect"}
        assert s["effect"] in ("+", "-")


def test_rich_case_scores_high():
    # people + landmark + matched candidates + needs -> well above base 0.5.
    assert score_case(_rich_case())["score"] >= 0.8


def test_confirmed_and_corroborated_tops_out():
    case = _rich_case(
        location_status="confirmed",
        location={"lat": 3.0, "lon": 101.0},
        report_ids=["r1", "r2"],
    )
    trust = score_case(case)
    assert trust["score"] == 1.0
    labels = {s["label"] for s in trust["signals"]}
    assert "location_confirmed" in labels
    assert "multiple_reports" in labels


def test_sparse_case_scores_low():
    sparse = {
        "people": None,
        "needs": [],
        "landmark": None,
        "candidates": [],
        "location": None,
        "location_status": "unknown",
        "original_text": "help",
        "report_ids": ["r1"],
    }
    trust = score_case(sparse)
    assert trust["score"] < 0.5
    labels = {s["label"] for s in trust["signals"]}
    assert "no_needs" in labels
    assert "no_location_signal" in labels
    assert "very_short_text" in labels


def test_deterministic():
    case = _rich_case()
    assert score_case(case) == score_case(case)


def test_never_mutates_input():
    case = _rich_case()
    before = dict(case)
    score_case(case)
    assert case == before
