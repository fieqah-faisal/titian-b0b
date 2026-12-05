"""Tests for backend.router.plan_route on a small synthetic graph (offline).

Builds a tiny MultiDiGraph by hand so routing logic (usable-road filtering,
fastest-path selection, boat fallback) is tested deterministically without
loading the real osmnx graph or hitting any network.
"""

from __future__ import annotations

import networkx as nx
import pytest

from backend.graph_loader import road_id_for
from backend.router import (
    Point,
    RESPONDER_BOAT,
    RESPONDER_NONE,
    RESPONDER_VEHICLE,
    plan_route,
)


@pytest.fixture
def grid():
    """A small directed graph:

        1 --(10s)-- 2 --(10s)-- 3     (top row, fast)
        |                       |
       (slow)                 (slow)
        |                       |
        4 --(50s)-- 5 --(50s)-- 6     (bottom row, slow)

    Nodes carry x(lon)/y(lat). Edges carry travel_time. Bidirectional so
    road_id (min_max) closures affect both ways.
    """
    G = nx.MultiDiGraph()
    coords = {
        1: (101.50, 3.05), 2: (101.51, 3.05), 3: (101.52, 3.05),
        4: (101.50, 3.04), 5: (101.51, 3.04), 6: (101.52, 3.04),
    }
    for n, (lon, lat) in coords.items():
        G.add_node(n, x=lon, y=lat)

    def bi(u, v, t):
        G.add_edge(u, v, travel_time=t, length=t * 10)
        G.add_edge(v, u, travel_time=t, length=t * 10)

    bi(1, 2, 10); bi(2, 3, 10)      # fast top row
    bi(4, 5, 50); bi(5, 6, 50)      # slow bottom row
    bi(1, 4, 30); bi(3, 6, 30)      # vertical connectors
    return G


def _staging_at(node_lonlat, name="Staging"):
    lon, lat = node_lonlat
    return Point(name=name, lat=lat, lon=lon)


def test_vehicle_takes_fastest_path(grid):
    # From node 1 (101.50, 3.05) to node 3 (101.52, 3.05): top row is fastest.
    staging = [Point(name="S", lat=3.05, lon=101.50)]
    plan = plan_route({"lat": 3.05, "lon": 101.52}, staging, [], {}, graph=grid)
    assert plan.responder == RESPONDER_VEHICLE
    # 10s + 10s = 20s = 0.33 min, rounded to 1 decimal by the router -> 0.3.
    assert plan.eta_min == pytest.approx(20 / 60, abs=0.05)
    assert plan.road_ids == [road_id_for(1, 2), road_id_for(2, 3)]


def test_closed_road_forces_detour(grid):
    # Close the 2-3 edge; router must detour via the slow bottom row.
    staging = [Point(name="S", lat=3.05, lon=101.50)]
    closures = {road_id_for(2, 3): "closed"}
    plan = plan_route({"lat": 3.05, "lon": 101.52}, staging, [], closures, graph=grid)
    assert plan.responder == RESPONDER_VEHICLE
    assert road_id_for(2, 3) not in plan.road_ids  # detour avoids the closed road


def test_unverified_excluded_like_closed(grid):
    staging = [Point(name="S", lat=3.05, lon=101.50)]
    plan = plan_route(
        {"lat": 3.05, "lon": 101.52},
        staging,
        [],
        {road_id_for(2, 3): "unverified"},
        graph=grid,
    )
    assert road_id_for(2, 3) not in plan.road_ids


def test_verified_open_and_no_doc_are_usable(grid):
    staging = [Point(name="S", lat=3.05, lon=101.50)]
    # Explicit verified_open on the fast edges must NOT exclude them.
    statuses = {road_id_for(1, 2): "verified_open", road_id_for(2, 3): "verified_open"}
    plan = plan_route({"lat": 3.05, "lon": 101.52}, staging, [], statuses, graph=grid)
    assert plan.road_ids == [road_id_for(1, 2), road_id_for(2, 3)]


def test_boat_fallback_when_no_vehicle_path(grid):
    # Close every edge out of node 1 so the target is unreachable by road.
    staging = [Point(name="S", lat=3.05, lon=101.50)]
    launch = [Point(name="Launch", lat=3.04, lon=101.52)]
    closures = {
        road_id_for(1, 2): "closed",
        road_id_for(1, 4): "closed",
    }
    plan = plan_route({"lat": 3.05, "lon": 101.52}, staging, launch, closures, graph=grid)
    assert plan.responder == RESPONDER_BOAT
    assert plan.from_point["name"] == "Launch"
    assert plan.eta_min is not None and plan.eta_min > 0
    assert plan.road_ids == []  # boat uses no road chain


def test_none_when_no_points(grid):
    plan = plan_route({"lat": 3.05, "lon": 101.52}, [], [], {}, graph=grid)
    assert plan.responder == RESPONDER_NONE


def test_chooses_nearest_of_multiple_staging(grid):
    # Two staging points; the one with the faster route to target wins.
    near = Point(name="Near", lat=3.05, lon=101.51)   # node 2, one hop to node 3
    far = Point(name="Far", lat=3.04, lon=101.50)     # node 4, long way round
    plan = plan_route({"lat": 3.05, "lon": 101.52}, [far, near], [], {}, graph=grid)
    assert plan.from_point["name"] == "Near"


def test_path_is_latlon_maps(grid):
    staging = [Point(name="S", lat=3.05, lon=101.50)]
    plan = plan_route({"lat": 3.05, "lon": 101.52}, staging, [], {}, graph=grid)
    for point in plan.path:
        assert set(point.keys()) == {"lat", "lon"}
        assert isinstance(point["lat"], float) and isinstance(point["lon"], float)
