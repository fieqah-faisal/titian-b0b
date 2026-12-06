"""Plan writer and replan loop (Checkpoint 2 priorities 1-write + 2).

This is the Firestore-facing half of routing. :mod:`backend.router` computes a
:class:`~backend.router.RoutePlan` from a graph + road statuses; this module
persists it as a ``plans/`` document, versions it, links it to its case
(``current_plan_id``), and writes a ``log/`` entry for each step. It also hosts
the replan loop: a ``roads/`` listener that, when any road changes, replans the
open cases whose current plan uses that road (AGENTS.md: "Replan on ANY roads/
document change").

Routing-decision rules enforced here (AGENTS.md):

* Plan only when the case has a **confirmed location coordinate** — a non-null
  ``location`` ``{lat, lon}`` map. ``location_status`` "uncertain"/"unknown",
  or a case with only ``candidates`` and no ``location``, is **not** routed; its
  status stays ``needs_info``. We never route to a candidate.
* Replan reacts to **any** ``roads/`` write (close, reopen, or status change),
  regardless of ``set_by``.
* A new plan is a new **version** with ``what_changed`` and ``reason``; the old
  plan document is kept (history), and ``case.current_plan_id`` points at the
  newest.

Open-case statuses that are eligible for (re)planning. A case that is already
dispatched/rescued/closed is left alone.
"""

from __future__ import annotations

from typing import Any, Iterable

from firebase_admin import firestore

from backend.graph_loader import load_graph
from backend.logging_safe import safe_log
from backend.router import Point, RESPONDER_NONE, plan_route

_PLANS_COLLECTION = "plans"
_CASES_COLLECTION = "cases"
_ROADS_COLLECTION = "roads"
_LOG_COLLECTION = "log"

# Case statuses whose plan should be (re)computed. Terminal/in-progress states
# are left untouched by the replan loop.
_OPEN_STATUSES = frozenset({"new", "needs_info", "ready"})

# Case location_status values that permit routing. We additionally require a
# non-null location coordinate (see _case_target), so "located" only routes once
# a coordinate has been confirmed onto the case.
_ROUTABLE_STATUSES = frozenset({"confirmed", "located"})


def _case_target(case: dict[str, Any]) -> dict[str, float] | None:
    """Return the confirmed ``{lat, lon}`` to route to, or ``None``.

    Per AGENTS.md we route only to a confirmed location coordinate, never to a
    candidate. So we require ``location`` to be a ``{lat, lon}`` map. A case with
    only ``candidates`` (``location`` null) returns ``None`` and is not routed.
    """
    location = case.get("location")
    if (
        isinstance(location, dict)
        and isinstance(location.get("lat"), (int, float))
        and isinstance(location.get("lon"), (int, float))
    ):
        return {"lat": float(location["lat"]), "lon": float(location["lon"])}
    return None


def _load_points(db) -> tuple[list[Point], list[Point]]:
    """Load staging and launch points.

    Reads the dashboard copy at ``dashboard/public/data/points.json`` (the
    shared source per AGENTS.md). Returns ``([], [])`` if unavailable, so the
    caller degrades gracefully rather than crashing.
    """
    import json
    import os

    path = os.environ.get("TITIAN_POINTS_PATH") or os.path.join(
        os.path.dirname(os.path.dirname(__file__)),
        "dashboard",
        "public",
        "data",
        "points.json",
    )
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return [], []
    staging = [Point(**p) for p in data.get("staging", []) if _valid_point(p)]
    launch = [Point(**p) for p in data.get("launch", []) if _valid_point(p)]
    return staging, launch


def _valid_point(p: Any) -> bool:
    return (
        isinstance(p, dict)
        and isinstance(p.get("name"), str)
        and isinstance(p.get("lat"), (int, float))
        and isinstance(p.get("lon"), (int, float))
    )


def _read_road_statuses(db) -> dict[str, str]:
    """Read all ``roads/`` docs into a ``road_id -> status`` map.

    Roads absent here are verified-open (usable) per the contract, so only
    documents that exist are included.
    """
    statuses: dict[str, str] = {}
    for doc in db.collection(_ROADS_COLLECTION).stream():
        data = doc.to_dict() or {}
        status = data.get("status")
        if isinstance(status, str):
            statuses[doc.id] = status
    return statuses


def _log(db, *, case_id: str | None, tool: str, summary: str) -> None:
    """Write a ``log/`` entry (actor "agent"). Never logs SOS text or secrets."""
    db.collection(_LOG_COLLECTION).add(
        {
            "time": firestore.SERVER_TIMESTAMP,
            "case_id": case_id,
            "actor": "agent",
            "tool": tool,
            "summary": summary,
        }
    )


def write_plan_for_case(
    db,
    case_id: str,
    *,
    what_changed: str,
    reason: str,
    road_statuses: dict[str, str] | None = None,
    staging: list[Point] | None = None,
    launch: list[Point] | None = None,
    graph=None,
) -> str | None:
    """Compute and persist a new plan version for ``case_id``.

    Reads the case, checks it is routable (open status + confirmed location),
    computes a route, writes a new ``plans/`` document with an incremented
    ``version``, updates ``case.current_plan_id``/``updated_at``, and logs the
    step. Returns the new plan id, or ``None`` when the case is not routable
    (unconfirmed location, non-open status, or nothing to plan from) — in which
    case a ``needs_info`` case is left as-is and the reason is logged.
    """
    case_ref = db.collection(_CASES_COLLECTION).document(case_id)
    snap = case_ref.get()
    if not snap.exists:
        return None
    case = snap.to_dict() or {}

    if case.get("status") not in _OPEN_STATUSES:
        return None  # dispatched/rescued/closed -> leave alone

    target = _case_target(case)
    if target is None or case.get("location_status") not in _ROUTABLE_STATUSES:
        # Not routable yet: no plan, status stays needs_info (AGENTS.md).
        _log(
            db,
            case_id=case_id,
            tool="plan_route",
            summary="No plan: location not confirmed (needs_info).",
        )
        return None

    if road_statuses is None:
        road_statuses = _read_road_statuses(db)
    if staging is None or launch is None:
        s, l = _load_points(db)
        staging = staging if staging is not None else s
        launch = launch if launch is not None else l
    if graph is None:
        graph = load_graph()

    plan = plan_route(target, staging, launch, road_statuses, graph=graph)
    if plan.responder == RESPONDER_NONE:
        _log(db, case_id=case_id, tool="plan_route", summary="No plan: no route from any point.")
        return None

    version = _next_version(db, case_id)
    plan_doc = {
        "case_id": case_id,
        "version": version,
        "responder": plan.responder,
        "from_point": plan.from_point,
        "path": plan.path,
        "road_ids": plan.road_ids,
        "eta_min": plan.eta_min,
        "what_changed": what_changed,
        "reason": reason,
        "field_check_road_ids": [],
        "created_at": firestore.SERVER_TIMESTAMP,
    }
    _, plan_ref = db.collection(_PLANS_COLLECTION).add(plan_doc)
    case_ref.update(
        {
            "current_plan_id": plan_ref.id,
            "status": "ready",
            "updated_at": firestore.SERVER_TIMESTAMP,
        }
    )
    _log(
        db,
        case_id=case_id,
        tool="plan_route",
        summary=(
            f"Plan v{version} ({plan.responder}) from {plan.from_point.get('name')}, "
            f"eta {plan.eta_min} min. {what_changed}"
        ),
    )
    return plan_ref.id


def _next_version(db, case_id: str) -> int:
    """Return the next plan version number for a case (max existing + 1)."""
    highest = 0
    for doc in (
        db.collection(_PLANS_COLLECTION).where("case_id", "==", case_id).stream()
    ):
        v = (doc.to_dict() or {}).get("version")
        if isinstance(v, int) and v > highest:
            highest = v
    return highest + 1


def cases_using_road(db, road_id: str) -> Iterable[tuple[str, dict[str, Any]]]:
    """Yield ``(case_id, case)`` for open cases whose current plan uses ``road_id``.

    Looks up each open case's ``current_plan_id`` plan and checks whether
    ``road_id`` is in that plan's ``road_ids``. Used by the replan loop to find
    which cases a road change affects.
    """
    for case_doc in (
        db.collection(_CASES_COLLECTION).where("status", "in", list(_OPEN_STATUSES)).stream()
    ):
        case = case_doc.to_dict() or {}
        plan_id = case.get("current_plan_id")
        if not plan_id:
            continue
        plan_snap = db.collection(_PLANS_COLLECTION).document(plan_id).get()
        if not plan_snap.exists:
            continue
        plan = plan_snap.to_dict() or {}
        if road_id in (plan.get("road_ids") or []):
            yield case_doc.id, case


def replan_for_road_change(db, road_id: str, status: str | None) -> list[str]:
    """Replan all open cases whose current plan uses ``road_id``.

    Called by the ``roads/`` listener when a road document changes. For each
    affected case, writes a new plan version describing the change and returns
    the list of case ids replanned. Reads road statuses and points once and
    reuses them across all affected cases.
    """
    road_statuses = _read_road_statuses(db)
    staging, launch = _load_points(db)
    graph = load_graph()

    what_changed = f"Road {road_id} status changed to {status or 'verified_open'}."
    reason = "A road on the current plan changed; recomputed the fastest usable route."

    replanned: list[str] = []
    for case_id, _case in cases_using_road(db, road_id):
        new_plan = write_plan_for_case(
            db,
            case_id,
            what_changed=what_changed,
            reason=reason,
            road_statuses=road_statuses,
            staging=staging,
            launch=launch,
            graph=graph,
        )
        if new_plan is not None:
            replanned.append(case_id)
    safe_log("replan.road_change", road_id=road_id, status=status, replanned=len(replanned))
    return replanned


def roads_listener(db, *, activate: bool = False):
    """``roads/`` change listener driving the replan loop (AGENTS.md priority 2).

    When ``activate`` is True, attaches an ``on_snapshot`` watch to the
    ``roads/`` collection and, for each **modified or added** road document,
    calls :func:`replan_for_road_change`. Inert by default (``activate=False``)
    so importing or wiring it never starts a background watch; the demo/runner
    turns it on explicitly. Returns the watch handle when active, else ``None``.
    """
    if not activate:
        return None

    def _on_snapshot(col_snapshot, changes, read_time):  # pragma: no cover - live only
        for change in changes:
            if change.type.name in ("ADDED", "MODIFIED"):
                doc = change.document
                data = doc.to_dict() or {}
                replan_for_road_change(db, doc.id, data.get("status"))

    return db.collection(_ROADS_COLLECTION).on_snapshot(_on_snapshot)
