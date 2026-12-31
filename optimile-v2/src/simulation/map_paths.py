"""Render static public-road geometry for planned sequences, not navigation directions."""

from __future__ import annotations
import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra
from scipy.spatial import cKDTree


def route_lines(graph, manifest, sequences, *, max_background_edges=12000):
    coords = np.asarray(graph["coords"], dtype=float)
    rows = np.asarray(graph["rows"])
    cols = np.asarray(graph["cols"])
    w = np.asarray(graph["base_seconds"])
    n = len(coords)
    if n == 0 or max_background_edges < 1:
        raise ValueError("Road graph is empty or background limit invalid.")
    # Local projection for snapping only. Real delivery points in this pilot are
    # already sampled from the public graph; reject distant unrelated inputs.
    scale = np.array([111000.0, 111000.0 * np.cos(np.radians(coords[:, 0].mean()))])
    tree = cKDTree(coords * scale)
    nodes = (manifest.depot, *manifest.stops)
    positions = np.array([(p.lat, p.lng) for p in nodes])
    distance, snapped = tree.query(positions * scale)
    if np.any(distance > 150):
        raise ValueError(
            "A delivery point is outside the supported road graph (150 m snap limit)."
        )
    by_id = {node: idx for node, idx in zip(manifest.node_ids, snapped)}
    g = csr_matrix((w, (rows, cols)), shape=(n, n))
    paths = []
    predecessors = {}
    for label, order, color in sequences:
        if any(node not in by_id for node in order):
            raise ValueError("Route contains unknown nodes.")
        poly = []
        stop_path_indices = []
        for a, b in zip(order, order[1:]):
            start, end = int(by_id[a]), int(by_id[b])
            if start not in predecessors:
                _, pred = dijkstra(
                    g, directed=True, indices=start, return_predecessors=True
                )
                if len(predecessors) >= 128:
                    predecessors.pop(next(iter(predecessors)))
                predecessors[start] = pred
            pred = predecessors[start]
            seq = [end]
            cur = end
            while cur != start:
                cur = int(pred[cur])
                if cur < 0 or len(seq) > n:
                    raise ValueError("Static road geometry route is unreachable.")
                seq.append(cur)
            points = coords[list(reversed(seq)), ::-1].tolist()
            poly.extend(points if not poly else points[1:])
            # Keep actual road-path boundaries for each delivery. Repeated
            # snapped nodes legitimately share an index.
            stop_path_indices.append({"stop_id": b, "path_index": len(poly) - 1})
        if len(poly) > 1:
            paths.append({
                "vehicle": label, "color": color, "path": poly,
                "stop_path_indices": stop_path_indices,
            })
    all_points = (
        np.array([p for r in paths for p in r["path"]]) if paths else positions[:, ::-1]
    )
    low = all_points.min(0) - 0.004
    high = all_points.max(0) + 0.004
    a = coords[rows, ::-1]
    b = coords[cols, ::-1]
    mask = np.all((a >= low) & (a <= high) & (b >= low) & (b <= high), axis=1)
    ix = np.flatnonzero(mask)
    # Keep a bounded canonical subset for visual context; route lines are never downsampled.
    if len(ix) > max_background_edges:
        ix = ix[:: int(np.ceil(len(ix) / max_background_edges))]
    roads = [{"path": [a[i].tolist(), b[i].tolist()]} for i in ix]
    return {
        "roads": roads,
        "paths": paths,
        "bounds": {
            "west": float(low[0]),
            "south": float(low[1]),
            "east": float(high[0]),
            "north": float(high[1]),
        },
    }


def road_times_for_manifest(graph, manifest):
    """Independent static-road estimate for user-provided local scenarios.

    Stops must snap within 150 m of the bounded road network; no outside-network
    straight-line fallback. Same snapped node is allowed for adjacent deliveries.
    """
    coords = np.asarray(graph["coords"], dtype=float)
    nodes = (manifest.depot, *manifest.stops)
    scale = np.array([111000.0, 111000.0 * np.cos(np.radians(coords[:, 0].mean()))])
    positions = np.array([(p.lat, p.lng) for p in nodes])
    distance, snapped = cKDTree(coords * scale).query(positions * scale)
    if np.any(distance > 150):
        bad = [manifest.node_ids[i] for i in np.flatnonzero(distance > 150)]
        raise ValueError(
            "Outside supported central Cairo road network (150 m snap limit): "
            + ", ".join(bad[:6])
        )
    net = csr_matrix(
        (graph["base_seconds"], (graph["rows"], graph["cols"])),
        shape=(len(coords), len(coords)),
    )
    return dijkstra(net, directed=True, indices=snapped)[:, snapped]


def road_matrix_for_manifest(graph, manifest):
    """Strict finite matrix for static research/input validation."""
    from src.localization.schema import TravelMatrix

    values = road_times_for_manifest(graph, manifest)
    if not np.isfinite(values).all():
        raise ValueError("Some stops are unreachable on the static road network.")
    return TravelMatrix(
        manifest.node_ids,
        values,
        "road_network_estimate",
        "Bounded Cairo OSM network; nominal road class speeds, no live traffic",
    )


def planning_road_costs(graph, weighted_graph, manifest):
    """Finite ML feature costs and delays, with unreachable directed arcs masked.

    A finite placeholder is needed only for model feature shape. The solver
    must prohibit every masked arc, including when preserving earlier routes.
    """
    from src.localization.schema import TravelMatrix

    nominal = road_times_for_manifest(graph, manifest)
    updated = nominal if weighted_graph is graph else road_times_for_manifest(weighted_graph, manifest)
    blocked = ~np.isfinite(nominal) | ~np.isfinite(updated)
    finite_nominal = np.where(np.isfinite(nominal), nominal, 0.)
    delta = np.zeros_like(nominal)
    np.subtract(updated, nominal, out=delta, where=~blocked)
    np.maximum(delta, 0., out=delta)
    base = TravelMatrix(manifest.node_ids, finite_nominal, "road_network_estimate",
                        "Bounded Cairo OSM network; nominal road class speeds")
    return base, delta, blocked
