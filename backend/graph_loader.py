"""Load the Sri Muda street graph once and expose road_id <-> edge helpers.

The graph (``data/srimuda.graphml``) is the routing substrate for
``plan_route`` and the replan loop. It is loaded as a ``networkx.MultiDiGraph``
via ``networkx.read_graphml`` (no osmnx dependency, so routing deploys to Cloud
Functions without GDAL/geopandas). ``read_graphml`` returns every attribute as a
string, so the numeric edge weights ``travel_time`` and ``length`` are coerced
to float on load (routing's ``nx.path_weight`` raises ``TypeError`` on string
weights). Loading is relatively slow, so this module caches the loaded graph
process-wide (lazy, load-once).

road_id convention (AGENTS.md): ``road_id = f"{min(u,v)}_{max(u,v)}"`` for the
two OSM node ids of an edge. This matches ``data/roads.geojson`` exactly (100%),
so a ``roads/{road_id}`` document status applies to the graph edge in **both**
directions — closing a road closes both ways, per the contract.

Pure routing data only; no Firestore or Gemini imports.
"""

from __future__ import annotations

import os
from typing import Any

# Default graph path, resolved relative to the repo root (parent of backend/).
_DEFAULT_GRAPH_PATH = os.path.join(
    os.path.dirname(os.path.dirname(__file__)), "data", "srimuda.graphml"
)

# Process-wide cache of the loaded graph, keyed by path.
_GRAPH_CACHE: dict[str, Any] = {}


def road_id_for(u: Any, v: Any) -> str:
    """Return the contract road_id for an edge between OSM nodes ``u`` and ``v``.

    ``road_id = smaller_node + "_" + larger_node`` (AGENTS.md), so both
    directions of a street share one id and one ``roads/`` status.
    """
    a, b = int(u), int(v)
    return f"{min(a, b)}_{max(a, b)}"


def load_graph(path: str | None = None):
    """Load (and cache) the street graph via networkx.

    Returns a ``networkx.MultiDiGraph`` with ``travel_time`` (seconds) and
    ``length`` (metres) coerced to float on every edge and ``x``(lon)/``y``(lat)
    on every node. The path resolves from ``TITIAN_GRAPH_PATH`` (so the
    functions runtime can point at a bundled copy), else the ``path`` argument,
    else the repo-root default. Cached per resolved path so repeated calls in
    one process are free.
    """
    resolved = os.environ.get("TITIAN_GRAPH_PATH") or path or _DEFAULT_GRAPH_PATH
    cached = _GRAPH_CACHE.get(resolved)
    if cached is not None:
        return cached
    import networkx as nx  # lazy: only when routing is actually used

    graph = nx.read_graphml(resolved)
    _coerce_edge_weights(graph)
    _GRAPH_CACHE[resolved] = graph
    return graph


def _coerce_edge_weights(graph) -> None:
    """Coerce edge ``travel_time`` and ``length`` to float in place.

    ``networkx.read_graphml`` returns every attribute as a string (the graphml
    declares ``attr.type='string'``); routing's ``nx.path_weight`` raises
    ``TypeError`` on string weights, so numeric edge weights must be float.
    Missing/None values are left untouched (guarded).
    """
    for _u, _v, _k, d in graph.edges(keys=True, data=True):
        for key in ("travel_time", "length"):
            val = d.get(key)
            if val is not None and not isinstance(val, float):
                d[key] = float(val)


def nearest_node(graph, lat: float, lon: float):
    """Return the graph node nearest to a ``(lat, lon)`` coordinate.

    Used to snap a staging/launch point or a case location onto the graph.

    Computed directly with an equirectangular (cos-lat corrected) distance over
    the node coordinates, so it needs no optional ``scikit-learn`` dependency
    (which ``osmnx.distance.nearest_nodes`` requires for an unprojected graph).
    For the Sri Muda area (~1100 nodes, a few km across) this is both accurate
    and fast.
    """
    import math

    lat_rad = math.radians(lat)
    cos_lat = math.cos(lat_rad)
    best_node = None
    best_d2 = float("inf")
    for node, data in graph.nodes(data=True):
        dlat = float(data["y"]) - lat
        dlon = (float(data["x"]) - lon) * cos_lat
        d2 = dlat * dlat + dlon * dlon
        if d2 < best_d2:
            best_d2 = d2
            best_node = node
    return best_node


def node_latlon(graph, node: Any) -> dict[str, float]:
    """Return a node's coordinate as a contract ``{"lat", "lon"}`` map."""
    data = graph.nodes[node]
    return {"lat": float(data["y"]), "lon": float(data["x"])}
