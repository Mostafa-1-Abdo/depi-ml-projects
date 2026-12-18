from __future__ import annotations

import argparse
import csv
import json
import random
from pathlib import Path
from typing import Any


def _find_eval_dir(explicit: str | None) -> Path:
    if explicit:
        p = Path(explicit)
        if not p.exists():
            raise FileNotFoundError(f"Evaluation directory not found: {p}")
        return p

    candidates = [
        Path("data/raw/model_apply_inputs"),
        Path("data/raw/almrrc2021-data-evaluation/model_apply_inputs"),
        Path("data/model_apply_inputs"),
    ]
    for c in candidates:
        if (c / "eval_route_data.json").exists():
            return c
    raise FileNotFoundError(
        "Could not find eval_route_data.json automatically. Pass --eval-dir <path>."
    )


def _pkg_volume_cm3(pkg: dict[str, Any]) -> float:
    dims = pkg.get("dimensions") or {}
    d = float(dims.get("depth_cm") or 0.0)
    h = float(dims.get("height_cm") or 0.0)
    w = float(dims.get("width_cm") or 0.0)
    return d * h * w


def _extract_departure_hhmm(route_info: dict[str, Any]) -> str:
    dep_raw = str(route_info.get("departure_time_utc") or "").strip()
    if "T" in dep_raw:
        return dep_raw.split("T", 1)[1][:5]
    if len(dep_raw) >= 5 and ":" in dep_raw:
        return dep_raw[:5]
    return "08:00"


def _pick_route_id(
    route_data: dict[str, Any],
    route_id: str | None,
    station: str | None,
    use_random: bool,
    seed: int,
) -> str:
    if route_id:
        if route_id not in route_data:
            raise KeyError(f"route_id not found: {route_id}")
        return route_id

    pool = list(route_data.keys())
    if station:
        station_upper = station.strip().upper()
        pool = [
            rid
            for rid in pool
            if str(route_data[rid].get("station_code", "")).upper() == station_upper
        ]
        if not pool:
            raise ValueError(f"No routes found for station={station_upper}")

    if use_random:
        return random.Random(seed).choice(pool)
    return pool[0]


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Export a real ALMRRC evaluation route to a CSV ready for Streamlit."
    )
    parser.add_argument("--eval-dir", type=str, default=None,
                        help="Path to model_apply_inputs")
    parser.add_argument("--route-id", type=str, default=None,
                        help="Specific route_id to export")
    parser.add_argument("--station", type=str, default=None,
                        help="Filter by station_code (e.g. DLA3)")
    parser.add_argument("--random", action="store_true",
                        help="Pick a random route from matching pool")
    parser.add_argument("--seed", type=int, default=42,
                        help="Seed for --random selection")
    parser.add_argument(
        "--out", type=str, default="workspace/sample_eval_route.csv", help="Output CSV path")
    args = parser.parse_args()

    eval_dir = _find_eval_dir(args.eval_dir)
    with (eval_dir / "eval_route_data.json").open("r", encoding="utf-8") as f:
        route_data = json.load(f)
    with (eval_dir / "eval_package_data.json").open("r", encoding="utf-8") as f:
        pkg_data = json.load(f)

    rid = _pick_route_id(route_data, args.route_id,
                         args.station, args.random, args.seed)
    route_info = route_data[rid]
    station_code = str(route_info.get("station_code", "")).upper()
    departure_time = _extract_departure_hhmm(route_info)
    stops_map: dict[str, Any] = route_info.get("stops", {})
    route_pkgs: dict[str, Any] = pkg_data.get(rid, {})

    rows: list[dict[str, Any]] = []
    for stop_id, stop_meta in stops_map.items():
        if str(stop_meta.get("type", "")).lower() == "station":
            continue

        pkgs_at_stop = route_pkgs.get(stop_id, {}) or {}
        vols = [_pkg_volume_cm3(p) for p in pkgs_at_stop.values()]
        total_vol = sum(vols)
        max_vol = max(vols) if vols else 0.0

        has_tw = any(
            bool((p.get("time_window") or {}).get("start_time_utc")
                 and (p.get("time_window") or {}).get("end_time_utc"))
            for p in pkgs_at_stop.values()
        )

        rows.append(
            {
                "stop_id": stop_id,
                "lat": float(stop_meta["lat"]),
                "lng": float(stop_meta["lng"]),
                "packages": len(pkgs_at_stop),
                "volume_cm3": round(total_vol, 2),
                "max_pkg_volume_cm3": round(max_vol, 2),
                "zone_id": str(stop_meta.get("zone_id") or ""),
                "has_time_window": has_tw,
                "tw_start_h": 0.0,
                "tw_end_h": 0.0,
                "station_code": station_code,
                "departure_time": departure_time,
            }
        )

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "stop_id",
        "lat",
        "lng",
        "packages",
        "volume_cm3",
        "max_pkg_volume_cm3",
        "zone_id",
        "has_time_window",
        "tw_start_h",
        "tw_end_h",
        "station_code",
        "departure_time",
    ]
    with out_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    print(f"Exported route_id : {rid}")
    print(f"Station code      : {station_code}")
    print(f"Departure time    : {departure_time}")
    print(f"Delivery stops    : {len(rows)}")
    print(f"Saved CSV to      : {out_path}")


if __name__ == "__main__":
    main()
