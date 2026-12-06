"""Titian Firebase Cloud Functions (Python, 2nd gen) — event-driven backend.

This package replaces the ``scripts/serve_demo.py`` poll loop with three
Firestore triggers that reuse the Titian ``backend`` modules unchanged:

* ``roads/{roadId}`` written  -> :func:`backend.planner.replan_for_road_change`
  (the headline feature: a coordinator closes a road on the dashboard and the
  affected cases' routes refresh within seconds, with no process running).
* ``reports/{reportId}`` created -> :func:`backend.processor.process_report`
  for the single new report (the single-report mirror of
  ``run_process_pending``), then the credential-free Telegram follow-up steps
  and, on a new case, dedup + trust scoring.
* ``cases/{caseId}`` written -> guarded :func:`backend.planner.write_plan_for_case`
  using the ``plan_unplanned`` precondition, so a case with a confirmed
  coordinate and no plan yet gets its first plan.

Credentials and config
-----------------------
* Firestore is reached through Application Default Credentials (ADC), which
  Cloud Functions provide automatically. **No** ``serviceAccount.json`` is
  bundled or referenced anywhere.
* The Gemini key comes only from the ``GEMINI_API_KEY`` Firebase secret
  (declared below as a :class:`SecretParam` and bound to the handlers that run
  extraction). It is never committed.
* ``EXTRACTOR=real`` and ``GEMINI_MODEL=gemini-3.8-flash`` are fixed for the
  deployed functions.

Bundled runtime data
---------------------
The routing data the backend reads lives in ``functions/data/`` (committed
copies of ``data/srimuda.graphml``, ``data/roads.geojson``,
``data/landmarks.geojson``, ``dashboard/public/data/points.json`` and
``dashboard/public/data/flood_area.geojson``). The FEAT-001 env overrides
(``TITIAN_GRAPH_PATH`` / ``TITIAN_POINTS_PATH`` / ``TITIAN_FLOOD_PATH``) are set
at module import, before any backend module resolves a path, so the backend
loads the bundled copies instead of the repo-root siblings that don't exist in
the deploy root. To regenerate the bundle, re-copy those five source files into
``functions/data/`` (see ``functions/README.md``).

Self-trigger safety
-------------------
``write_plan_for_case`` sets ``current_plan_id`` + ``status="ready"`` on
success. The ``cases/{caseId}`` handler only acts when the case is open,
located/confirmed, carries a coordinate, and has **no** ``current_plan_id`` —
so the self-write it produces no longer satisfies the precondition and the
handler does not re-trigger itself endlessly. Dedup/trust scoring (which write
``cases/``) run only on the report-created path, never unconditionally on the
cases trigger, so they cannot drive a retrigger loop either.
"""

from __future__ import annotations

import os

# ---------------------------------------------------------------------------
# Resolve bundled data + runtime config BEFORE importing any backend module
# that reads these at import/resolve time. os.environ.setdefault never clobbers
# a value the operator exported, so an explicit deployment override still wins.
# ---------------------------------------------------------------------------

_HERE = os.path.dirname(os.path.abspath(__file__))
_DATA = os.path.join(_HERE, "data")

# FEAT-001 path overrides -> point the backend at the committed bundle copies.
os.environ.setdefault("TITIAN_GRAPH_PATH", os.path.join(_DATA, "srimuda.graphml"))
os.environ.setdefault("TITIAN_POINTS_PATH", os.path.join(_DATA, "points.json"))
os.environ.setdefault("TITIAN_FLOOD_PATH", os.path.join(_DATA, "flood_area.geojson"))

# Backend runtime config (read by backend.config.load_config).
os.environ.setdefault("EXTRACTOR", "real")
os.environ.setdefault("GEMINI_MODEL", "gemini-3.8-flash")
os.environ.setdefault("FIREBASE_PROJECT_ID", "titian-b0b")

# Bundled landmarks copy for the locate step (backend.processor.Deps).
_LANDMARKS_PATH = os.path.join(_DATA, "landmarks.geojson")

import firebase_admin  # noqa: E402
from firebase_admin import firestore as admin_firestore  # noqa: E402
from firebase_functions import firestore_fn  # noqa: E402
from firebase_functions.params import SecretParam  # noqa: E402

from backend.config import Config  # noqa: E402
from backend.enrich import dedup_cases, score_all_cases  # noqa: E402
from backend.extractor.real_gemini import RealGeminiExtractor  # noqa: E402
from backend.planner import (  # noqa: E402
    _OPEN_STATUSES,
    _ROUTABLE_STATUSES,
    replan_for_road_change,
    write_plan_for_case,
)
from backend.processor import Deps, ProcessOutcome, process_report  # noqa: E402
from followups import (  # noqa: E402
    attach_shared_locations,
    attach_text_replies,
    draft_followups,
)

# The Gemini key is read ONLY from this Firebase secret, never a committed file.
# Set it before the first deploy with:
#     firebase functions:secrets:set GEMINI_API_KEY
GEMINI_API_KEY = SecretParam("GEMINI_API_KEY")

# Initialize the default Firebase app exactly once, with ADC (no credential
# file). firebase_admin keeps a process-global app registry and raises if the
# default app is initialized twice, so guard on the existing app.
try:
    firebase_admin.get_app()
except ValueError:
    firebase_admin.initialize_app()


def _db():
    """Return the ADC-authenticated Firestore client for the default app."""
    return admin_firestore.client()


def _build_deps(db) -> Deps:
    """Build processor :class:`Deps` with the real Gemini extractor.

    The Gemini key is pulled from the ``GEMINI_API_KEY`` secret at call time
    (only valid inside a handler that binds the secret). ``EXTRACTOR`` is real
    and the model is pinned to ``gemini-3.8-flash``. No cache is used in the
    functions runtime (each invocation is short-lived). The locate step reads
    the bundled landmarks copy.
    """
    config = Config(
        firebase_project_id=os.environ["FIREBASE_PROJECT_ID"],
        extractor="real",
        gemini_api_key=GEMINI_API_KEY.value(),
        gemini_model="gemini-3.8-flash",
        firestore_emulator_host=None,
    )
    extractor = RealGeminiExtractor(
        api_key=config.gemini_api_key,
        model=config.gemini_model,
    )
    return Deps(db=db, extractor=extractor, cache=None, landmarks_path=_LANDMARKS_PATH)


# ---------------------------------------------------------------------------
# (a) roads/{roadId} written -> replan affected open cases (headline feature).
#     Needs no Gemini secret: routing reads only Firestore + the bundled graph.
# ---------------------------------------------------------------------------


@firestore_fn.on_document_written(document="roads/{roadId}")
def on_roads_written(
    event: firestore_fn.Event[firestore_fn.Change[firestore_fn.DocumentSnapshot | None]],
) -> None:
    """Replan every open case whose current plan uses the changed road."""
    road_id = event.params["roadId"]
    after = event.data.after if event.data is not None else None
    status = None
    if after is not None:
        data = after.to_dict() or {}
        status = data.get("status")
    replan_for_road_change(_db(), road_id, status)


# ---------------------------------------------------------------------------
# (b) reports/{reportId} created -> process the single new report.
#     Binds the Gemini secret because the real extractor runs here. Mirrors
#     run_process_pending for one report: process_report re-checks the pending
#     predicate, so image-only / already-processed reports are safely skipped.
#     Open point #3 (DECIDED to include): the credential-free Telegram
#     follow-up steps (text replies + shared locations, both Firestore-only,
#     no bot token, no outbound call) run here, and dedup + trust scoring run
#     only when a new case was written — the same ordering serve_demo.py uses.
# ---------------------------------------------------------------------------


@firestore_fn.on_document_created(
    document="reports/{reportId}", secrets=[GEMINI_API_KEY]
)
def on_report_created(
    event: firestore_fn.Event[firestore_fn.DocumentSnapshot | None],
) -> None:
    """Turn one newly-created report into a case (single-report intake path)."""
    db = _db()

    # Fold a Telegram reply / shared location into the case we asked about
    # before the normal processor runs, exactly as serve_demo.py orders it.
    # These are Firestore-only and need no Gemini key.
    replies = _safe("replies", attach_text_replies, db)

    snapshot = event.data
    report = {"id": event.params["reportId"]}
    if snapshot is not None:
        report.update(snapshot.to_dict() or {})
    outcome = process_report(report, _build_deps(db))

    attached = _safe("shared locations", attach_shared_locations, db)

    # Dedup + trust scoring write cases/ so they must NOT run on the cases
    # trigger; run them here only when the report path changed something.
    if replies or attached or outcome.kind is ProcessOutcome.WRITTEN:
        dedup_cases(db)
        score_all_cases(db)

    # Draft the one follow-up question for any open, unlocated case. Writes a
    # messages/ doc with status "waiting"; the separate bot sends it once a
    # coordinator approves it. No Telegram credentials used here.
    _safe("follow-ups", draft_followups, db)


# ---------------------------------------------------------------------------
# (c) cases/{caseId} written -> guarded first plan (plan_unplanned precondition).
#     Open point #1 (DECIDED): a status/plan-id precondition is the self-write
#     guard — no sentinel field is added to cases/. write_plan_for_case sets
#     current_plan_id + status="ready" on success, which breaks the precondition
#     on the resulting self-write, so this handler terminates in one hop.
#     dedup/trust are deliberately NOT run here (open point #2): they write
#     cases/ and would re-trigger; they stay on the report path above.
# ---------------------------------------------------------------------------


@firestore_fn.on_document_written(document="cases/{caseId}")
def on_case_written(
    event: firestore_fn.Event[firestore_fn.Change[firestore_fn.DocumentSnapshot | None]],
) -> None:
    """Plan an open, located case that has a coordinate but no plan yet."""
    after = event.data.after if event.data is not None else None
    if after is None:
        return  # deletion -> nothing to plan
    case = after.to_dict() or {}

    # plan_unplanned precondition (serve_demo.plan_unplanned):
    #   open status, routable location_status, non-null location, no plan yet,
    #   and not merged into another case.
    if case.get("status") not in _OPEN_STATUSES:
        return
    if case.get("current_plan_id") or case.get("merged_into"):
        return
    if not case.get("location") or case.get("location_status") not in _ROUTABLE_STATUSES:
        return

    write_plan_for_case(
        _db(),
        event.params["caseId"],
        what_changed="Initial plan computed.",
        reason="Fastest usable-road route from the nearest staging point.",
    )


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------


def _safe(name: str, fn, *args):
    """Run an optional follow-up step; a failure there never blocks intake.

    Mirrors serve_demo._safe: a follow-up error is swallowed (never printing SOS
    text) so a glitch in the Firestore-only follow-up steps cannot fail the
    report-created trigger.
    """
    try:
        return fn(*args) or 0
    except Exception:  # noqa: BLE001 - follow-ups are best-effort, never fatal
        return 0
