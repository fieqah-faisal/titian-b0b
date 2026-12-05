"""Seed command: clearly-labeled fictional fixtures with stable IDs.

This writes a small set of **fictional** demo fixtures so Person B's dashboard
has data to render and a known point for the first map check, without touching
live intake records (Requirement 10). Every fixture:

* uses a **stable, reserved-prefix document id** (``seed-...``) written with
  ``set()`` — never ``add()`` — so rerunning ``seed`` overwrites the same doc
  and never duplicates (Requirements 10.4, 10.5);
* carries a ``fixture: true`` label so it is unmistakably demo data, never a
  real extraction result (Requirement 10.3);
* is confined to the reserved ids below, so the seed never writes to an
  auto-id live record (Requirement 10.6).

Fixtures written
----------------
========================  ============  ========================================
Document id               Collection    Purpose
========================  ============  ========================================
``seed-case-demo``        ``cases``     Sample case for the dashboard queue.
``seed-plan-demo``        ``plans``     Sample plan referencing ``seed-case-demo``.
``seed-map-demo``         ``cases``     Map-check case with KNOWN fictional
                                        coordinates and ``location_status`` =
                                        ``"confirmed"`` so a pin renders at a
                                        predictable spot.
========================  ============  ========================================

These ids are documented here and in ``backend/README.md`` for Person B
(Requirement 10.7). All coordinates are fictional (within the Taman Sri Muda
demo area) and clearly fixture-labelled.

The write path uses ``set()`` on the fixed ref (not the transactional
``Case_Writer``, which is for live intake), because seeding is intentionally an
overwrite-in-place of known ids, not an idempotent-link-of-a-report.
"""

from __future__ import annotations

from typing import Any

from firebase_admin import firestore

from backend.schema import (
    CASE_CANDIDATES,
    CASE_CREATED_AT,
    CASE_LANDMARK,
    CASE_LANGUAGE,
    CASE_LOCATION,
    CASE_LOCATION_STATUS,
    CASE_NEEDS,
    CASE_ORIGINAL_TEXT,
    CASE_PEOPLE,
    CASE_REPORT_IDS,
    CASE_SUMMARY_EN,
    CASE_UPDATED_AT,
    neutral_defaults,
)

__all__ = [
    "FIXTURE_LABEL",
    "SEED_CASE_ID",
    "SEED_PLAN_ID",
    "SEED_MAP_ID",
    "seed",
]

# Reserved label marking a document as fictional demo data (Requirement 10.3).
FIXTURE_LABEL = "fixture"

# Stable, reserved-prefix fixture ids (Requirements 10.4). Documented for
# Person B (Requirement 10.7).
SEED_CASE_ID = "seed-case-demo"
SEED_PLAN_ID = "seed-plan-demo"
SEED_MAP_ID = "seed-map-demo"

_CASES_COLLECTION = "cases"
_PLANS_COLLECTION = "plans"

# Known fictional coordinates for the map-check fixture, inside the Taman Sri
# Muda demo area (matches the landmark data region). Contract axis order.
_MAP_DEMO_LOCATION = {"lat": 3.0245, "lon": 101.5200}


def _fixture_case() -> dict[str, Any]:
    """Build the sample dashboard case fixture (``seed-case-demo``).

    A contract-complete case with fictional but realistic content, so Person B
    sees a populated queue entry. Uses neutral defaults for the out-of-scope
    fields and carries the fixture label.
    """
    case = neutral_defaults()  # status/trust/candidates/merged_into/current_plan_id/location
    case[CASE_REPORT_IDS] = []  # fictional: not linked to a real report
    case[CASE_PEOPLE] = 3
    case[CASE_NEEDS] = ["elderly", "mobility"]
    case[CASE_LANDMARK] = "surau"
    case[CASE_LOCATION_STATUS] = "located"
    case[CASE_CANDIDATES] = [
        {"name": "Surau Al-Amin (demo)", "lat": 3.0231, "lon": 101.5226},
        {"name": "Surau Kemuning Utama (demo)", "lat": 3.0258, "lon": 101.5183},
    ]
    case[CASE_LANGUAGE] = "mixed"
    case[CASE_SUMMARY_EN] = (
        "FICTIONAL DEMO: 3 people behind a surau; an elderly person has limited "
        "mobility. Seed fixture for the dashboard — not a real report."
    )
    case[CASE_ORIGINAL_TEXT] = "Kami 3 orang, ada warga emas belakang surau (contoh demo)"
    case[FIXTURE_LABEL] = True
    case[CASE_CREATED_AT] = firestore.SERVER_TIMESTAMP
    case[CASE_UPDATED_AT] = firestore.SERVER_TIMESTAMP
    return case


def _fixture_map_case() -> dict[str, Any]:
    """Build the map-check case fixture (``seed-map-demo``).

    Distinct from the sample case (Requirement 10.2): it carries **known
    fictional coordinates** and ``location_status = "confirmed"`` so Person B's
    map renders a pin at a predictable spot.
    """
    case = neutral_defaults()
    case[CASE_REPORT_IDS] = []
    case[CASE_PEOPLE] = 2
    case[CASE_NEEDS] = ["medical"]
    case[CASE_LANDMARK] = "Dewan Serbaguna (demo)"
    case[CASE_LOCATION] = dict(_MAP_DEMO_LOCATION)  # known fictional coords
    case[CASE_LOCATION_STATUS] = "confirmed"
    case[CASE_LANGUAGE] = "en"
    case[CASE_SUMMARY_EN] = (
        "FICTIONAL DEMO (MAP CHECK): 2 people needing medical help at a known "
        "fictional point. Seed fixture to verify the map pin renders."
    )
    case[CASE_ORIGINAL_TEXT] = "Map-check fixture at a known fictional location (demo)"
    case[FIXTURE_LABEL] = True
    case[CASE_CREATED_AT] = firestore.SERVER_TIMESTAMP
    case[CASE_UPDATED_AT] = firestore.SERVER_TIMESTAMP
    return case


def _fixture_plan() -> dict[str, Any]:
    """Build the sample plan fixture (``seed-plan-demo``).

    A contract-shaped ``plans/`` document referencing ``seed-case-demo``. Plan
    generation is out of scope for Checkpoint 1, so this is a clearly-labelled
    fictional placeholder (``responder: "none"``) — it does not come from the
    routing tool.
    """
    return {
        "case_id": SEED_CASE_ID,
        "version": 1,
        "responder": "none",
        "from_point": {"name": "Staging (demo)", "lat": 3.0245, "lon": 101.5200},
        "path": [],
        "road_ids": [],
        "eta_min": None,
        "what_changed": "FICTIONAL DEMO seed plan — not from the routing tool.",
        "reason": "Seed fixture so the dashboard plan panel has sample data.",
        "field_check_road_ids": [],
        FIXTURE_LABEL: True,
        "created_at": firestore.SERVER_TIMESTAMP,
    }


def seed(db: Any) -> dict[str, str]:
    """Write the fictional fixtures to Firestore with stable ids.

    Each fixture is written with ``set()`` on its reserved-prefix id, so running
    ``seed`` any number of times keeps exactly one document per id and never
    duplicates or creates auto-id records (Requirements 10.4, 10.5, 10.6).

    Parameters
    ----------
    db:
        A Firestore client (from
        :func:`backend.firebase_client.get_firestore_client`).

    Returns
    -------
    dict[str, str]
        Mapping of a short fixture name to the ``collection/id`` path written,
        so the CLI can report exactly what was seeded.
    """
    cases = db.collection(_CASES_COLLECTION)
    plans = db.collection(_PLANS_COLLECTION)

    cases.document(SEED_CASE_ID).set(_fixture_case())
    plans.document(SEED_PLAN_ID).set(_fixture_plan())
    cases.document(SEED_MAP_ID).set(_fixture_map_case())

    return {
        "case": f"{_CASES_COLLECTION}/{SEED_CASE_ID}",
        "plan": f"{_PLANS_COLLECTION}/{SEED_PLAN_ID}",
        "map": f"{_CASES_COLLECTION}/{SEED_MAP_ID}",
    }
