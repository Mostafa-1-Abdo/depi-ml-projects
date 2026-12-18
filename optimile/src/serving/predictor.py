from __future__ import annotations

import json
import pickle
from dataclasses import asdict, dataclass
from functools import lru_cache
from typing import Any

import numpy as np

from src.inference import (
    DEPOT_COORDS,
    load_tier1_artifacts,
    load_tier2_artifacts,
    load_tier3_policy,
    predict_integrated_route,
)
from src.pipeline.paths import build_paths


@dataclass(frozen=True)
class PredictionResult:
    route_id: str | None
    station: str
    stop_count: int
    drive_time_seconds: float
    service_time_seconds: float
    total_time_seconds: float
    drive_time_minutes: float
    service_time_minutes: float
    total_time_minutes: float
    ordered_stops: list[str]
    sequence: list[int]
    itinerary: list[dict[str, Any]]
    baselines: dict[str, Any]
    optimization: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def inspect_serving_artifacts() -> dict[str, Any]:
    paths = build_paths(create_missing_dirs=False)
    required_files = {
        "tier1_model": paths.artifacts_tier1_dir / "tier1_best_tree_model.joblib",
        "tier1_history": paths.artifacts_tier1_dir / "place_history_tables.npz",
        "tier2_model": paths.artifacts_tier2_dir / "tier2_best_tree_model.joblib",
        "tier2_features": paths.artifacts_tier2_dir / "tier2_feature_cols.json",
        "tier2_mappings": paths.artifacts_tier2_dir / "tier2_cat_mappings.json",
        "tier2_history": paths.artifacts_tier2_dir / "tier2_place_history.pkl",
        "tier3_ppo_policy": paths.artifacts_tier3_dir / "tier3_ppo_policy.pt",
        "tier3_config": paths.artifacts_tier3_dir / "tier3_config.json",
    }
    checks = {name: p.is_file() for name, p in required_files.items()}
    missing = [name for name, ok in checks.items() if not ok]
    cache_path = paths.artifacts_tier3_dir / "raw_routes_cache_full.pkl"
    return {
        "ready": not missing,
        "checks": checks,
        "missing": missing,
        "route_cache_available": cache_path.is_file(),
    }


def warmup_models() -> dict[str, Any]:
    paths = build_paths(create_missing_dirs=False)
    status = inspect_serving_artifacts()
    if not status["ready"]:
        return {"warmed": False, **status}

    load_tier1_artifacts(paths.artifacts_tier1_dir)
    t2_model, _, _, _ = load_tier2_artifacts(paths.artifacts_tier2_dir)
    _, t3_cfg = load_tier3_policy(paths.artifacts_tier3_dir)
    return {
        "warmed": True,
        "tier2_model_class": type(t2_model).__name__,
        "tier3_strategy": t3_cfg.get("best_strategy"),
        **status,
    }


@lru_cache(maxsize=1)
def _load_route_cache(cache_path_str: str) -> dict[str, Any]:
    with open(cache_path_str, "rb") as file:
        cache = pickle.load(file)
    if not isinstance(cache, dict) or "routes" not in cache:
        raise ValueError("Invalid route cache structure.")
    return cache


def get_available_routes(split: str = "test", limit: int = 100) -> list[dict[str, Any]]:
    paths = build_paths(create_missing_dirs=False)
    cache_path = paths.artifacts_tier3_dir / "raw_routes_cache_full.pkl"
    if not cache_path.is_file():
        raise FileNotFoundError(f"Optional route cache not available: {cache_path}")
    cache = _load_route_cache(str(cache_path.resolve()))
    routes = cache["routes"].get(split)
    if routes is None:
        raise ValueError(f"Unknown dataset split: {split}")
    return [
        {
            "route_id": str(r["route_id"]),
            "station": str(r["station"]),
            "n": int(r["n"]),
            "quality": str(r.get("quality", "Unknown")),
            "dep_hour": int(r.get("dep_hour", -1)),
            "dow": int(r.get("dow", -1)),
        }
        for r in routes[:limit]
    ]


def _wrap_result(result: dict[str, Any]) -> PredictionResult:
    return PredictionResult(
        route_id=None if result["route_id"] is None else str(result["route_id"]),
        station=str(result["station"]),
        stop_count=len(result["ordered_node_ids"]),
        drive_time_seconds=float(result["drive_time_seconds"]),
        service_time_seconds=float(result["service_time_seconds"]),
        total_time_seconds=float(result["total_time_seconds"]),
        drive_time_minutes=float(result["drive_time_minutes"]),
        service_time_minutes=float(result["service_time_minutes"]),
        total_time_minutes=float(result["total_time_minutes"]),
        ordered_stops=list(result["ordered_node_ids"]),
        sequence=list(result["sequence"]),
        itinerary=list(result["itinerary"]),
        baselines=dict(result["baselines"]),
        optimization=dict(result["optimization"]),
    )


def _assert_ready() -> None:
    status = inspect_serving_artifacts()
    if not status["ready"]:
        raise FileNotFoundError("Serving artifacts incomplete: " + ", ".join(status["missing"]))


def predict_live_route(
    *,
    station: str,
    stops: list[dict[str, Any]],
    route_id: str | None = None,
    seed: int = 42,
) -> PredictionResult:
    """Run live Tier 1/2/3 inference on arbitrary delivery stops (depot auto-prepended)."""
    _assert_ready()
    if station not in DEPOT_COORDS:
        raise ValueError(f"Unknown station '{station}'. Valid stations: {sorted(DEPOT_COORDS)}")
    if not stops:
        raise ValueError("At least 1 delivery stop is required.")

    depot_lat, depot_lng = DEPOT_COORDS[station]
    n = len(stops) + 1
    route: dict[str, Any] = {
        "route_id": route_id or f"live_{station}_{len(stops)}stops",
        "station": station,
        "n": n,
        "node_ids": [f"DEPOT_{station}"] + [str(s["stop_id"]) for s in stops],
        "lat": np.asarray([depot_lat] + [float(s["lat"]) for s in stops], dtype=np.float32),
        "lng": np.asarray([depot_lng] + [float(s["lng"]) for s in stops], dtype=np.float32),
        "zone_raw": [""] + [str(s.get("zone_id") or "") for s in stops],
        "packages": np.asarray([0.0] + [float(s["packages"]) for s in stops], dtype=np.float32),
        "volume": np.asarray([0.0] + [float(s["volume_cm3"]) for s in stops], dtype=np.float32),
        "maxvol": np.asarray([0.0] + [float(s["max_pkg_volume_cm3"]) for s in stops], dtype=np.float32),
        "has_tw": np.asarray([0.0] + [1.0 if s.get("has_time_window") else 0.0 for s in stops], dtype=np.float32),
        "tw_start_h": np.asarray([0.0] + [float(s.get("tw_start_h", 0.0)) for s in stops], dtype=np.float32),
        "tw_end_h": np.asarray([0.0] + [float(s.get("tw_end_h", 0.0)) for s in stops], dtype=np.float32),
    }
    paths = build_paths(create_missing_dirs=False)
    return _wrap_result(predict_integrated_route(route, paths=paths, seed=seed))


def predict_route_by_id(route_id: str, split: str = "test", seed: int = 42) -> PredictionResult:
    _assert_ready()
    paths = build_paths(create_missing_dirs=False)
    cache_path = paths.artifacts_tier3_dir / "raw_routes_cache_full.pkl"
    if not cache_path.is_file():
        raise FileNotFoundError(f"Optional route cache not available: {cache_path}")

    cache = _load_route_cache(str(cache_path.resolve()))
    routes = cache["routes"].get(split)
    if routes is None:
        raise ValueError(f"Unknown dataset split: {split}")

    route = next((item for item in routes if str(item["route_id"]) == str(route_id)), None)
    if route is None:
        raise ValueError(f"Route '{route_id}' not found in split '{split}'.")

    return _wrap_result(predict_integrated_route(route, paths=paths, seed=seed))


def get_e2e_report() -> dict[str, Any]:
    paths = build_paths(create_missing_dirs=False)
    report_path = paths.reports_dir / "e2e_evaluation_report.json"
    if not report_path.is_file():
        raise FileNotFoundError(f"E2E report not found: {report_path}")
    return json.loads(report_path.read_text(encoding="utf-8"))