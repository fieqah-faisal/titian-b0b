"""Tests for backend.locate — landmark matching against landmarks.geojson."""

from __future__ import annotations

import json

from backend.locate import load_landmarks, match_landmark

# A small synthetic landmark set so tests don't depend on the real data file.
_FIXTURE = {
    "type": "FeatureCollection",
    "features": [
        {"type": "Feature", "properties": {"name": "Surau Al-Amin", "amenity": "place_of_worship"},
         "geometry": {"type": "Point", "coordinates": [101.5226, 3.0231]}},
        {"type": "Feature", "properties": {"name": "Surau Kemuning", "amenity": "place_of_worship"},
         "geometry": {"type": "Point", "coordinates": [101.5183, 3.0258]}},
        {"type": "Feature", "properties": {"name": "SK Taman Sri Muda", "amenity": "school"},
         "geometry": {"type": "Point", "coordinates": [101.5300, 3.0400]}},
        {"type": "Feature", "properties": {"name": "Dewan Serbaguna", "amenity": "community_centre"},
         "geometry": {"type": "Point", "coordinates": [101.5350, 3.0450]}},
    ],
}


def _write_fixture(tmp_path):
    p = tmp_path / "landmarks.geojson"
    p.write_text(json.dumps(_FIXTURE), encoding="utf-8")
    return str(p)


def test_load_landmarks_normalizes_axis(tmp_path):
    lms = load_landmarks(_write_fixture(tmp_path))
    assert len(lms) == 4
    first = lms[0]
    # GeoJSON [lon, lat] -> contract lat/lon.
    assert first["lat"] == 3.0231 and first["lon"] == 101.5226


def test_match_surau_returns_all_suraus(tmp_path):
    path = _write_fixture(tmp_path)
    out = match_landmark("surau", path=path)
    names = [c["name"] for c in out]
    assert "Surau Al-Amin" in names and "Surau Kemuning" in names
    # Candidates are {name, lat, lon} maps (contract axis).
    for c in out:
        assert set(c.keys()) == {"name", "lat", "lon"}


def test_match_named_landmark_substring(tmp_path):
    path = _write_fixture(tmp_path)
    out = match_landmark("belakang Dewan Serbaguna", path=path)
    assert out and out[0]["name"] == "Dewan Serbaguna"


def test_amenity_synonym_sekolah_matches_school(tmp_path):
    path = _write_fixture(tmp_path)
    out = match_landmark("sekolah", path=path)
    assert any(c["name"] == "SK Taman Sri Muda" for c in out)


def test_no_match_returns_empty(tmp_path):
    assert match_landmark("nonexistent place xyz", path=_write_fixture(tmp_path)) == []


def test_none_or_empty_landmark_returns_empty(tmp_path):
    path = _write_fixture(tmp_path)
    assert match_landmark(None, path=path) == []
    assert match_landmark("   ", path=path) == []


def test_missing_file_fails_soft():
    # Requirement 7.7: a missing landmark file yields no candidates, never raises.
    assert match_landmark("surau", path="does/not/exist.geojson") == []
    assert load_landmarks("does/not/exist.geojson") == []


def test_limit_bounds_candidates(tmp_path):
    path = _write_fixture(tmp_path)
    out = match_landmark("surau", path=path, limit=1)
    assert len(out) == 1
