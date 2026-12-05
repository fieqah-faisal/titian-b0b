"""plan_route: fastest vehicle path over usable roads, with boat fallback.

Implements Checkpoint 2 priority 1 (vehicle routing) and priority 3 (boat
fallback), per the AGENTS.md "Routing decisions":

* **Usable roads only.** An edge is usable unless its ``roads/{road_id}``
  document has status ``"closed"`` or ``"unverified"``. A road with **no**
  document is verified-open (usable); status ``"verified_open"`` is usable.
  Because ``road_id`` is direction-agnostic (min_max of the two node ids), an
  unusable road is excluded in **both** directions.
* **Fastest path by travel_time.** Dijkstra minimizes summed edge
  ``travel_time`` (seconds); ``eta_min`` is that sum / 60.
* **From the nearest staging point.** Of the configured staging points, the one
  whose route to the case is fastest is chosen as ``from_point``.
* **Boat fallback.** When **no** vehicle path exists from any staging point over
  usable roads, the plan is a boat plan from the nearest launch point
  (``responder: "boat"``). Otherwise ``responder: "vehicle"``. A boat plan has
  an empty ``road_ids`` / ``path`` chain (open water is not a road network) and
  a straight-line ``from_point`` -> target reference.

This module is pure routing logic over an in-memory graph plus a
``road_statuses`` mapping. It does **not** read Firestore or write plans; the
caller (the plan writer / replan loop) supplies the road statuses and persists
the returned plan dict. That keeps routing testable offline with a synthetic
graph and status map.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from backend.graph_loader import load_graph, nearest_node, node_latlon, road_id_for

# roads/ status values that make an edge UNUSABLE for vehicle routing. A road
# with no document, or status "verified_open", is usable.
_UNUSABLE_STATUSES = frozenset({"closed", "unverified"})

# Responder kinds (contract enum values on plans/).
RESPONDER_VEHICLE = "vehicle"
RESPONDER_BOAT = "boat"
RESPONDER_NONE = "none"


@dataclass(frozen=True)
class Point:
    """A named staging/launch point with a contract ``{lat, lon}`` coordinate."""

    name: str
    lat: float
    lon: float


@dataclass
class RoutePlan:
    """A computed plan, shaped for the ``plans/`` contract (minus metadata).

    The caller adds ``case_id``, ``version``, ``what_changed``, ``reason``,
    ``field_check_road_ids`` and ``created_at`` before writing to Firestore.
    """

    responder: str
    from_point: dict[str, Any]
    path: list[dict[str, float]] = field(default_factory=list)
    road_ids: list[str] = field(default_factory=list)
    eta_min: float | None = None


def _edge_is_usable(u: Any, v: Any, road_statuses: dict[str, str]) -> bool:
    """True iff the edge between ``u`` and ``v`` is usable for vehicle routing.

    Unusable when its ``road_id`` has a status in ``closed``/``unverified``.
    Absent from ``road_statuses`` (no doc) or ``verified_open`` -> usable.
    """
    status = road_statuses.get(road_id_for(u, v))
    return status not in _UNUSABLE_STATUSES


def _usable_view(graph, road_statuses: dict[str, str]):
    """Return a networkx subgraph view with unusable edges removed.

    Uses an edge filter so no copy of the graph is made. Both directions of an
    unusable ``road_id`` are dropped because the id is direction-agnostic.
    """
    import networkx as nx

    def _filter_edge(u, v, k):  # MultiDiGraph edge filter takes (u, v, key)
        return _edge_is_usable(u, v, road_statuses)

    return nx.subgraph_view(graph, filter_edge=_filter_edge)


def _shortest(graph, source, target):
    """Return (node_path, total_travel_time_seconds) or (None, None) if no path.

    Dijkstra over the ``travel_time`` edge weight. ``None`` when the target is
    unreachable from the source in the (already usable-filtered) graph.
    """
    import networkx as nx

    try:
        node_path = nx.shortest_path(graph, source, target, weight="travel_time")
    except (nx.NetworkXNoPath, nx.NodeNotFound):
        return None, None
    total = nx.path_weight(graph, node_path, weight="travel_time")
    return node_path, total


def _edge_road_ids(node_path: list[Any]) -> list[str]:
    """Return the ordered list of road_ids along a node path."""
    return [road_id_for(node_path[i], node_path[i + 1]) for i in range(len(node_path) - 1)]


def _path_latlon(graph, node_path: list[Any]) -> list[dict[str, float]]:
    """Return the node path as a list of contract ``{lat, lon}`` maps."""
    return [node_latlon(graph, n) for n in node_path]


def _haversine_min(a: dict[str, float], b: dict[str, float], speed_kmh: float = 20.0) -> float:
    """Rough boat ETA (minutes): straight-line distance at a nominal speed.

    Open-water boat travel has no road network, so this is a deliberate
    straight-line estimate (not a faked routing result): great-circle distance
    between the launch point and the target divided by a nominal boat speed.
    """
    r = 6371.0  # km
    dlat = math.radians(b["lat"] - a["lat"])
    dlon = math.radians(b["lon"] - a["lon"])
    lat1, lat2 = math.radians(a["lat"]), math.radians(b["lat"])
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    km = 2 * r * math.asin(math.sqrt(h))
    return (km / speed_kmh) * 60.0


def plan_route(
    target: dict[str, float],
    staging: list[Point],
    launch: list[Point],
    road_statuses: dict[str, str],
    *,
    graph=None,
) -> RoutePlan:
    """Compute the fastest usable-road vehicle plan, or a boat fallback.

    Args:
        target: The case location to route **to**, a ``{"lat", "lon"}`` map.
            The caller must only pass a confirmed location (never a candidate),
            per AGENTS.md routing decisions.
        staging: Candidate vehicle origins; the fastest is chosen.
        launch: Candidate boat origins, used only for the boat fallback.
        road_statuses: ``road_id -> status`` from the ``roads/`` collection.
            Roads absent here are verified-open (usable).
        graph: Optional pre-loaded graph (injectable for tests). Loaded from
            ``data/srimuda.graphml`` when ``None``.

    Returns:
        A :class:`RoutePlan`. ``responder == "vehicle"`` with a real road chain
        and ``eta_min`` when a usable path exists; otherwise ``responder ==
        "boat"`` from the nearest launch point; ``responder == "none"`` only
        when neither staging nor launch points are available to plan from.
    """
    if graph is None:
        graph = load_graph()

    usable = _usable_view(graph, road_statuses)
    target_node = nearest_node(graph, target["lat"], target["lon"])

    # --- Vehicle: try every staging point, keep the fastest usable path. -----
    best: tuple[float, list[Any], Point] | None = None
    for point in staging:
        source = nearest_node(graph, point.lat, point.lon)
        node_path, total = _shortest(usable, source, target_node)
        if node_path is None:
            continue
        if best is None or total < best[0]:
            best = (total, node_path, point)

    if best is not None:
        total, node_path, point = best
        return RoutePlan(
            responder=RESPONDER_VEHICLE,
            from_point={"name": point.name, "lat": point.lat, "lon": point.lon},
            path=_path_latlon(graph, node_path),
            road_ids=_edge_road_ids(node_path),
            eta_min=round(total / 60.0, 1),
        )

    # --- Boat fallback: no vehicle path over usable roads (AGENTS.md). -------
    if launch:
        # Nearest launch point to the target by straight-line distance.
        nearest_launch = min(
            launch,
            key=lambda p: _haversine_min({"lat": p.lat, "lon": p.lon}, target),
        )
        from_point = {
            "name": nearest_launch.name,
            "lat": nearest_launch.lat,
            "lon": nearest_launch.lon,
        }
        return RoutePlan(
            responder=RESPONDER_BOAT,
            from_point=from_point,
            path=[from_point, dict(target)],  # straight-line reference, not a road chain
            road_ids=[],
            eta_min=round(_haversine_min(from_point, target), 1),
        )

    # --- Nothing to plan from. -----------------------------------------------
    return RoutePlan(responder=RESPONDER_NONE, from_point={}, path=[], road_ids=[], eta_min=None)
