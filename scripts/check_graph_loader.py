"""Verify the networkx graph loader is behavior-preserving vs osmnx.

data/srimuda.graphml declares every attribute attr.type='string'. osmnx's
``load_graphml`` coerces edge travel_time/length and node x/y to float and node
ids to int; ``networkx.read_graphml`` returns everything as str. The new
``backend.graph_loader`` path uses networkx only and coerces the numeric edge
weights to float. This script proves the two loaders produce an identical hero
route (same road_ids, same eta_min) and that nearest_node agrees.

osmnx is imported ONLY by this local check, as the reference loader. It is
never used by the functions code path or listed in functions/requirements.txt
(osmnx pulls GDAL/geopandas, which do not deploy to Cloud Functions).

Run from the repo root with PYTHONPATH set to the repo root:
    python scripts/check_graph_loader.py
Exits 0 on an exact match, non-zero with a clear message on mismatch.
"""

from __future__ import annotations

import os
import sys

from backend.graph_loader import (
    _DEFAULT_GRAPH_PATH,
    _coerce_edge_weights,
    nearest_node,
)
from backend.router import Point, plan_route

# Hero case target + staging points (empty launch / road_statuses: vehicle route
# over the full open road network).
_HERO_TARGET = {"lat": 3.0231112, "lon": 101.5225512}
_STAGING = [
    Point(name="Staging A", lat=3.0312, lon=101.5205),
    Point(name="Staging B", lat=3.0208, lon=101.5168),
]


def _load_osmnx_graph():
    """Reference loader: the osmnx graph (local check only, never deployed)."""
    import osmnx as ox

    return ox.load_graphml(_DEFAULT_GRAPH_PATH)


def _load_networkx_graph():
    """New loader path: networkx.read_graphml + the same float coercion.

    Reads directly (not via load_graph) so the per-path cache cannot conflate
    this graph with the osmnx reference graph.
    """
    import networkx as nx

    graph = nx.read_graphml(_DEFAULT_GRAPH_PATH)
    _coerce_edge_weights(graph)
    return graph


def main() -> int:
    osmnx_graph = _load_osmnx_graph()
    nx_graph = _load_networkx_graph()

    osmnx_plan = plan_route(_HERO_TARGET, _STAGING, [], {}, graph=osmnx_graph)
    nx_plan = plan_route(_HERO_TARGET, _STAGING, [], {}, graph=nx_graph)

    osmnx_node = nearest_node(osmnx_graph, _HERO_TARGET["lat"], _HERO_TARGET["lon"])
    nx_node = nearest_node(nx_graph, _HERO_TARGET["lat"], _HERO_TARGET["lon"])

    problems: list[str] = []
    if str(osmnx_node) != str(nx_node):
        problems.append(f"nearest_node differs: osmnx={osmnx_node!r} networkx={nx_node!r}")
    if osmnx_plan.road_ids != nx_plan.road_ids:
        problems.append(
            f"road_ids differ:\n  osmnx    = {osmnx_plan.road_ids}\n  networkx = {nx_plan.road_ids}"
        )
    if osmnx_plan.eta_min != nx_plan.eta_min:
        problems.append(
            f"eta_min differs: osmnx={osmnx_plan.eta_min} networkx={nx_plan.eta_min}"
        )

    if problems:
        print("MISMATCH between osmnx and networkx loaders:")
        for p in problems:
            print("  - " + p)
        return 1

    print("OK: osmnx and networkx loaders agree on the hero route.")
    print(f"  nearest_node = {nx_node}")
    print(f"  road_ids = {nx_plan.road_ids}")
    print(f"  eta_min  = {nx_plan.eta_min}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
