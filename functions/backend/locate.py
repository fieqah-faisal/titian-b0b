"""Landmark locate step: match an extracted landmark against landmarks.geojson.

This module implements the Checkpoint 1 "locate" step (Requirement 7, Option a):
given the landmark string an extractor pulled from an SOS message, it looks that
landmark up in the shared ``data/landmarks.geojson`` file and returns zero or
more *candidate* coordinates.

Key contract decisions (Requirement 7):

* A landmark match produces ``candidates`` — never a confirmed ``location``. A
  message that mentions "surau" cannot say *which* surau (there are several in
  the data), so the backend offers the nearby matches for the Dashboard_User to
  choose from. ``location`` stays ``None`` until a human confirms one.
* With one or more matches, the caller sets ``location_status = "located"``.
  With no match, it stays ``"uncertain"``. This module returns only the
  candidate list; the processor/validator apply the status.
* GeoJSON stores coordinates as ``[lon, lat]``; the Titian contract stores
  ``{"lat": ..., "lon": ...}`` maps. Conversion happens here so no caller has to
  remember the axis order.
* **Fail-soft (Requirement 7.7).** A missing, unreadable, or malformed landmark
  file yields an empty candidate list, never an exception — a report must never
  fail to process because the optional locate data is absent.

Matching is deliberately simple and deterministic: case-insensitive substring
matching between the extracted landmark and each landmark's ``name``, in both
directions (so "surau" matches "Surau Al-Amin", and "Masjid Al-Azahariah"
matches a mention of "Al-Azahariah"). An amenity-class fallback maps common
Malay/English landmark words (surau, masjid, sekolah/school, ...) to the
OSM ``amenity`` tag so a generic word still finds the right class of place.

Pure standard library only (``json``, ``hashlib`` is not needed here); no
firebase/genai imports, so this stays importable and testable offline.
"""

from __future__ import annotations

import json
import os
from typing import Any

# Default path to the shared landmark file, resolved relative to the repo root
# (the parent of the backend/ package). Callers may override via load_landmarks.
_DEFAULT_LANDMARKS_PATH = os.path.join(
    os.path.dirname(os.path.dirname(__file__)), "data", "landmarks.geojson"
)

# Generic landmark words -> OSM amenity class. Lets a bare "surau" or "sekolah"
# match the right class of place even when no name substring lines up. Keys are
# lowercase; matched as whole words against the extracted landmark text.
_AMENITY_SYNONYMS: dict[str, str] = {
    "surau": "place_of_worship",
    "masjid": "place_of_worship",
    "mosque": "place_of_worship",
    "gereja": "place_of_worship",
    "church": "place_of_worship",
    "kuil": "place_of_worship",
    "temple": "place_of_worship",
    "tokong": "place_of_worship",
    "sekolah": "school",
    "school": "school",
    "dewan": "community_centre",
    "community": "community_centre",
    "balai": "community_centre",
}


def load_landmarks(path: str | None = None) -> list[dict[str, Any]]:
    """Load landmark features from a GeoJSON file, failing soft.

    Returns a list of normalized landmark dicts ``{"name", "amenity", "lat",
    "lon"}``. A missing, unreadable, or malformed file (or any feature without a
    usable Point geometry) yields an empty list rather than raising
    (Requirement 7.7).
    """
    resolved = path or _DEFAULT_LANDMARKS_PATH
    try:
        with open(resolved, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        # Missing file, permission error, or invalid JSON -> treat as empty.
        return []

    features = data.get("features") if isinstance(data, dict) else None
    if not isinstance(features, list):
        return []

    landmarks: list[dict[str, Any]] = []
    for feature in features:
        if not isinstance(feature, dict):
            continue
        geometry = feature.get("geometry")
        props = feature.get("properties")
        if not isinstance(geometry, dict) or not isinstance(props, dict):
            continue
        if geometry.get("type") != "Point":
            continue
        coords = geometry.get("coordinates")
        # GeoJSON Point coordinates are [lon, lat].
        if (
            not isinstance(coords, (list, tuple))
            or len(coords) < 2
            or not all(isinstance(c, (int, float)) for c in coords[:2])
        ):
            continue
        lon, lat = float(coords[0]), float(coords[1])
        name = props.get("name")
        amenity = props.get("amenity")
        landmarks.append(
            {
                "name": str(name) if name is not None else None,
                "amenity": str(amenity) if amenity is not None else None,
                "lat": lat,
                "lon": lon,
            }
        )
    return landmarks


def _tokens(text: str) -> set[str]:
    """Lowercase alphanumeric word tokens of ``text`` for whole-word matching."""
    cleaned = "".join(ch.lower() if ch.isalnum() else " " for ch in text)
    return {tok for tok in cleaned.split() if tok}


def match_landmark(
    landmark: str | None,
    landmarks: list[dict[str, Any]] | None = None,
    *,
    path: str | None = None,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """Return candidate ``{name, lat, lon}`` maps for an extracted landmark.

    Args:
        landmark: The landmark string the extractor produced (may be ``None``).
        landmarks: Pre-loaded landmark list (as from :func:`load_landmarks`).
            When ``None``, the file at ``path`` (or the default) is loaded.
        path: Optional landmark-file path, used only when ``landmarks`` is
            ``None``.
        limit: Maximum number of candidates to return (keeps the ``candidates``
            array bounded for a generic word like "surau").

    Returns:
        A list of ``{"name", "lat", "lon"}`` maps (contract axis order), at most
        ``limit`` long. Empty when ``landmark`` is falsy, when there are no
        landmarks, or when nothing matches (Requirement 7.5, 7.6).
    """
    if not landmark or not landmark.strip():
        return []

    if landmarks is None:
        landmarks = load_landmarks(path)
    if not landmarks:
        return []

    query = landmark.strip().lower()
    query_tokens = _tokens(landmark)
    # Amenity classes implied by generic words in the query (surau, sekolah...).
    wanted_amenities = {
        _AMENITY_SYNONYMS[tok] for tok in query_tokens if tok in _AMENITY_SYNONYMS
    }

    name_matches: list[dict[str, Any]] = []
    amenity_matches: list[dict[str, Any]] = []
    for lm in landmarks:
        name = (lm.get("name") or "").strip()
        name_lower = name.lower()
        candidate = {"name": name or None, "lat": lm["lat"], "lon": lm["lon"]}

        # Strong signal: substring match either direction between the query and
        # the landmark name (e.g. "surau" in "surau al-amin", or a named
        # landmark mentioned in full).
        if name_lower and (query in name_lower or name_lower in query):
            name_matches.append(candidate)
            continue

        # Weaker signal: the query names a class of place (surau/sekolah/...) and
        # this landmark is in that OSM amenity class.
        if wanted_amenities and lm.get("amenity") in wanted_amenities:
            amenity_matches.append(candidate)

    # Prefer name matches; fall back to amenity-class matches. Both preserve the
    # file's order, so results are deterministic.
    ordered = name_matches + amenity_matches
    return ordered[:limit]
