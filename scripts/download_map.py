import osmnx as ox

PLACE = "Taman Sri Muda, Shah Alam, Malaysia"

G = ox.graph_from_address(PLACE, dist=2000, network_type="drive")
G = ox.add_edge_travel_times(ox.add_edge_speeds(G))
ox.save_graphml(G, "data/srimuda.graphml")


def save(gdf, path, cols):
    cols = [c for c in cols if c in gdf.columns]
    out = gdf[cols + ["geometry"]].copy()
    for c in cols:
        out[c] = out[c].astype(str)
    out.to_file(path, driver="GeoJSON")


edges = ox.graph_to_gdfs(G, nodes=False).reset_index()
edges["road_id"] = [f"{min(u, v)}_{max(u, v)}" for u, v in zip(edges["u"], edges["v"])]
edges = edges.drop_duplicates("road_id")
save(edges, "data/roads.geojson", ["road_id", "name", "bridge"])

lm = ox.features_from_address(
    PLACE,
    tags={"amenity": ["place_of_worship", "school", "community_centre"]},
    dist=2000,
).reset_index()
lm["geometry"] = lm.geometry.centroid
save(lm, "data/landmarks.geojson", ["name", "amenity"])

print("bridges:", sorted({str(d.get("name")) for u, v, d in G.edges(data=True) if d.get("bridge")}))
