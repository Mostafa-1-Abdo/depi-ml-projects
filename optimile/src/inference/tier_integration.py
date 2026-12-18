from __future__ import annotations

from typing import Any

import numpy as np

from src.pipeline.paths import build_paths

from .feature_engineering import encode_zone_hierarchy
from .tier1_inference import predict_matrix_from_artifacts
from .tier2_inference import predict_service_times_from_artifacts
from .tier3_inference import predict_route_order, tour_cost_raw


def _nearest_neighbor_tour(M: np.ndarray) -> list[int]:
    n = M.shape[0]
    visited = np.zeros(n, dtype=bool)
    visited[0] = True
    tour = [0]
    cur = 0
    for _ in range(n - 1):
        row = np.where(visited, np.inf, M[cur])
        nxt = int(np.argmin(row))
        tour.append(nxt)
        visited[nxt] = True
        cur = nxt
    return tour


def _pct_saving(optimized: float, baseline: float) -> float | None:
    if baseline <= 1e-6:
        return None
    return float(((baseline - optimized) / baseline) * 100.0)


def predict_integrated_route(
    route: dict[str, Any],
    paths=None,
    *,
    seed: int | None = 42,
) -> dict[str, Any]:
    """Run Tier 1 -> Tier 2 (reporting only) -> Tier 3 without service-time leakage."""
    paths = paths or build_paths(create_missing_dirs=False)

    required = {
        "n", "lat", "lng", "station", "zone_raw",
        "packages", "volume", "maxvol", "has_tw", "tw_start_h", "tw_end_h",
    }
    missing = required - route.keys()
    if missing:
        raise ValueError(f"Route is missing required fields: {sorted(missing)}")

    n = int(route["n"])
    if n < 2:
        raise ValueError("A route must contain a depot and at least one customer.")

    # Auto-compute local per-route zone hierarchy when absent (enables live inference)
    enriched_route = dict(route)
    if "zc" not in enriched_route or enriched_route["zc"] is None:
        enriched_route["zc"] = encode_zone_hierarchy(enriched_route["zone_raw"])

    # Tier 1: directed travel-time matrix
    travel_matrix = np.asarray(
        predict_matrix_from_artifacts(enriched_route, paths.artifacts_tier1_dir),
        dtype=np.float32,
    )
    if travel_matrix.shape != (n, n):
        raise ValueError(f"Tier 1 returned {travel_matrix.shape}; expected {(n, n)}.")
    if not np.isfinite(travel_matrix).all() or (travel_matrix < 0).any():
        raise ValueError("Tier 1 returned invalid travel-time values.")

    # Tier 2: service times (strictly excluded from PPO inputs)
    service_times = np.asarray(
        predict_service_times_from_artifacts(enriched_route, paths.artifacts_tier2_dir),
        dtype=np.float32,
    )
    if service_times.shape != (n,):
        raise ValueError(f"Tier 2 returned {service_times.shape}; expected {(n,)}.")
    if not np.isfinite(service_times).all() or (service_times < 0).any():
        raise ValueError("Tier 2 returned invalid service-time values.")
    service_times = service_times.copy()
    service_times[0] = 0.0

    # Tier 3: PPO + local search polish
    optimization_input = dict(enriched_route)
    optimization_input["M"] = travel_matrix
    optimization = predict_route_order(
        optimization_input,
        artifacts_dir=paths.artifacts_tier3_dir,
        seed=seed,
    )

    sequence = [int(node) for node in optimization["sequence"]]
    if len(sequence) != n or sequence[0] != 0 or set(sequence) != set(range(n)):
        raise RuntimeError("Tier 3 returned an invalid route sequence.")

    node_ids = enriched_route.get("node_ids") or [str(i) for i in range(n)]
    lat_arr = np.asarray(enriched_route["lat"], dtype=np.float64)
    lng_arr = np.asarray(enriched_route["lng"], dtype=np.float64)
    zones = list(enriched_route["zone_raw"])

    itinerary: list[dict[str, Any]] = []
    cum_drive = 0.0
    cum_service = 0.0
    for step_idx, node in enumerate(sequence):
        leg_drive = 0.0 if step_idx == 0 else float(travel_matrix[sequence[step_idx - 1], node])
        cum_drive += leg_drive
        eta_s = cum_drive + cum_service
        svc_s = float(service_times[node])
        cum_service += svc_s
        etd_s = eta_s + svc_s
        itinerary.append(
            {
                "order": step_idx,
                "node_index": node,
                "stop_id": str(node_ids[node]),
                "is_depot": node == 0,
                "lat": float(lat_arr[node]),
                "lng": float(lng_arr[node]),
                "zone_id": str(zones[node] or ""),
                "leg_drive_seconds": leg_drive,
                "service_seconds": svc_s,
                "eta_seconds": eta_s,
                "etd_seconds": etd_s,
            }
        )

    drive_time = float(cum_drive)
    service_time = float(cum_service)
    total_time = drive_time + service_time

    input_cost = tour_cost_raw(list(range(n)), travel_matrix)
    nn_tour = _nearest_neighbor_tour(travel_matrix)
    nn_cost = tour_cost_raw(nn_tour, travel_matrix)

    baselines: dict[str, Any] = {
        "input_order_drive_seconds": input_cost,
        "saving_vs_input_pct": _pct_saving(drive_time, input_cost),
        "nearest_neighbor_drive_seconds": nn_cost,
        "saving_vs_nn_pct": _pct_saving(drive_time, nn_cost),
    }
    if enriched_route.get("actual_order") is not None:
        actual_cost = tour_cost_raw(enriched_route["actual_order"], travel_matrix)
        baselines["actual_driver_drive_seconds"] = actual_cost
        baselines["saving_vs_driver_pct"] = _pct_saving(drive_time, actual_cost)

    return {
        "route_id": enriched_route.get("route_id"),
        "station": enriched_route.get("station"),
        "sequence": sequence,
        "ordered_node_ids": [str(node_ids[i]) for i in sequence],
        "itinerary": itinerary,
        "travel_time_matrix": travel_matrix,
        "service_times": service_times,
        "drive_time_seconds": drive_time,
        "service_time_seconds": service_time,
        "total_time_seconds": total_time,
        "drive_time_minutes": drive_time / 60.0,
        "service_time_minutes": service_time / 60.0,
        "total_time_minutes": total_time / 60.0,
        "baselines": baselines,
        "optimization": optimization,
    }