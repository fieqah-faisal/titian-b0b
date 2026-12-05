"""Tests for backend.dedup — conservative duplicate detection."""

from __future__ import annotations

from backend.dedup import find_duplicates, is_duplicate


def test_same_landmark_overlapping_needs_is_duplicate():
    a = {"landmark": "surau", "needs": ["mobility"], "people": 4}
    b = {"landmark": "belakang surau", "needs": ["mobility", "elderly"], "people": 5}
    assert is_duplicate(a, b)


def test_different_place_is_not_duplicate():
    a = {"landmark": "surau", "needs": ["mobility"], "people": 4}
    b = {"landmark": "masjid", "needs": ["medical"], "people": 2}
    assert not is_duplicate(a, b)


def test_same_place_but_no_corroboration_is_not_duplicate():
    # Same landmark, but no overlapping needs and incomparable people counts.
    a = {"landmark": "surau", "needs": ["medical"], "people": None}
    b = {"landmark": "surau", "needs": ["child"], "people": None}
    assert not is_duplicate(a, b)


def test_matched_candidates_agree_on_location():
    a = {"landmark": None, "candidates": [{"name": "Surau Al-Amin"}], "needs": ["mobility"], "people": 3}
    b = {"landmark": None, "candidates": [{"name": "Surau Al-Amin"}], "needs": ["mobility"], "people": 3}
    assert is_duplicate(a, b)


def test_find_duplicates_links_newer_to_older():
    a = ("c1", {"landmark": "surau", "needs": ["mobility"], "people": 4, "merged_into": None})
    b = ("c2", {"landmark": "surau", "needs": ["mobility"], "people": 5, "merged_into": None})
    c = ("c3", {"landmark": "masjid", "needs": ["medical"], "people": 2, "merged_into": None})
    links = find_duplicates([a, b, c])
    assert links == [("c2", "c1")]  # newer (c2) merged into older canonical (c1)


def test_already_merged_case_is_skipped():
    a = ("c1", {"landmark": "surau", "needs": ["mobility"], "people": 4, "merged_into": None})
    b = ("c2", {"landmark": "surau", "needs": ["mobility"], "people": 4, "merged_into": "c0"})
    assert find_duplicates([a, b]) == []


def test_each_duplicate_merges_into_one_canonical():
    # Three same-incident cases: c2 and c3 both merge into c1, not into each other.
    a = ("c1", {"landmark": "surau", "needs": ["mobility"], "people": 4, "merged_into": None})
    b = ("c2", {"landmark": "surau", "needs": ["mobility"], "people": 4, "merged_into": None})
    c = ("c3", {"landmark": "surau", "needs": ["mobility"], "people": 4, "merged_into": None})
    links = find_duplicates([a, b, c])
    assert ("c2", "c1") in links
    assert ("c3", "c1") in links
    # c3 never links to c2 (a duplicate is not a canonical).
    assert ("c3", "c2") not in links
