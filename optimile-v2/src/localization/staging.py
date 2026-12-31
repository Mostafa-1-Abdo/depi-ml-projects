"""Prepare auditable, streaming training-stage tables from normalized routes.

This is a data interchange layer, not the V1 feature engineering/training code.
It preserves label provenance and never treats predicted costs as ground truth.
"""
from __future__ import annotations

import csv
import hashlib
import json
import random
import shutil
import tempfile
from collections import Counter
from pathlib import Path

from .schema import RouteManifest, TravelMatrix, finite, identifier

_LABEL_SOURCES = {"observed", "provided", "road_network_estimate", "simulation"}
_TRAINING_SPLITS = {"train", "val", "test"}
_ROUTE_FIELDS = ["source_kind", "source_name", "route_id", "split", "station_code",
                 "region", "departure_date", "departure_time", "departure_timezone"]
_TRAVEL_FIELDS = _ROUTE_FIELDS + [
    "from_stop_id", "to_stop_id", "from_lat", "from_lng", "to_lat", "to_lng",
    "from_is_depot", "to_is_depot", "from_zone", "to_zone",
    "target_transit_time_seconds", "label_source_kind", "label_source_name",
]
_SERVICE_FIELDS = _ROUTE_FIELDS + [
    "stop_id", "lat", "lng", "zone_id", "packages", "volume_cm3", "max_pkg_volume_cm3",
    "has_time_window", "target_service_seconds", "label_type",
]


def _route_fields(route):
    return dict(source_kind=route.source_kind, source_name=route.source_name,
                route_id=route.route_id, split=route.split, station_code=route.depot.code,
                region=route.depot.region, departure_date=route.departure_date,
                departure_time=route.departure_time, departure_timezone=route.departure_timezone)


def _edge_rows(route, matrix, max_pairs_per_origin, seed):
    matrix = matrix.aligned(route.node_ids)
    if matrix.source_kind not in _LABEL_SOURCES:
        raise ValueError(f"Matrix source {matrix.source_kind!r} is not a permitted training label.")
    ids = route.node_ids
    if route.split == "train" and max_pairs_per_origin is not None:
        material = json.dumps([seed, route.source_name, route.route_id], ensure_ascii=False).encode("utf-8")
        rng = random.Random(int.from_bytes(hashlib.sha256(material).digest(), "big"))
        driver = {} if route.driver_order is None else dict(zip(route.driver_order, route.driver_order[1:]))
        for i, origin in enumerate(ids):
            candidates = [j for j in range(len(ids)) if j != i]
            selected = set(rng.sample(candidates, min(max_pairs_per_origin, len(candidates))))
            if origin in driver:
                selected.add(ids.index(driver[origin]))
            for j in sorted(selected):
                yield origin, ids[j], float(matrix.values[i, j]), matrix.source_kind, matrix.source_name
    else:
        # Validation/test always retain the complete available label matrix.
        for i, origin in enumerate(ids):
            for j, target in enumerate(ids):
                if i != j:
                    yield origin, target, float(matrix.values[i, j]), matrix.source_kind, matrix.source_name


def _sparse_edge_rows(route, path):
    """Accept observed/provided sparse labels; absent edges are not zero-filled."""
    seen = set()
    ids = set(route.node_ids)
    fields = {"from_stop_id", "to_stop_id", "travel_time_seconds", "source_kind", "source_name"}
    with Path(path).open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not fields <= set(reader.fieldnames or []):
            raise ValueError("Sparse labels CSV is missing required columns.")
        for row in reader:
            origin = identifier(row["from_stop_id"], "from_stop_id")
            target = identifier(row["to_stop_id"], "to_stop_id")
            key = origin, target
            if origin not in ids or target not in ids or origin == target or key in seen:
                raise ValueError(f"Invalid or duplicate sparse edge: {key}.")
            seen.add(key)
            label_kind = row["source_kind"]
            if label_kind not in _LABEL_SOURCES:
                raise ValueError(f"Unsupported sparse label source: {label_kind}.")
            yield origin, target, finite(row["travel_time_seconds"], "travel_time_seconds", minimum=0), label_kind, identifier(row["source_name"], "source_name")


def export_staging(cases_path: str | Path, output_dir: str | Path, *,
                   max_pairs_per_origin: int | None = None, seed: int = 42) -> dict:
    """Build separate travel/planned/observed tables and a label coverage report.

    Case index paths are relative to the index file. Only explicit train/val/test
    route splits are accepted. Existing outputs are never overwritten.
    """
    cases_path, output_dir = Path(cases_path).resolve(), Path(output_dir).resolve()
    if output_dir.exists():
        raise FileExistsError(f"Staging output already exists: {output_dir}")
    if max_pairs_per_origin is not None and (isinstance(max_pairs_per_origin, bool) or not isinstance(max_pairs_per_origin, int) or max_pairs_per_origin < 1):
        raise ValueError("max_pairs_per_origin must be a positive integer.")
    cases = json.loads(cases_path.read_text(encoding="utf-8"))
    if not isinstance(cases, list) or not cases:
        raise ValueError("Staging index must be a nonempty JSON array.")
    root = cases_path.parent
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    temp_dir = Path(tempfile.mkdtemp(prefix=".optimile-stage-", dir=output_dir.parent))
    seen = set()
    counts = Counter()
    source_counts = Counter()
    try:
        with (
            (temp_dir / "travel_pairs.csv").open("w", newline="", encoding="utf-8") as travel,
            (temp_dir / "planned_service_stops.csv").open("w", newline="", encoding="utf-8") as planned,
            (temp_dir / "observed_service_stops.csv").open("w", newline="", encoding="utf-8") as observed,
        ):
            travel_writer, planned_writer, observed_writer = (
                csv.DictWriter(travel, fieldnames=_TRAVEL_FIELDS),
                csv.DictWriter(planned, fieldnames=_SERVICE_FIELDS),
                csv.DictWriter(observed, fieldnames=_SERVICE_FIELDS),
            )
            for writer in (travel_writer, planned_writer, observed_writer):
                writer.writeheader()
            for case in cases:
                if not isinstance(case, dict) or "manifest" not in case or set(case) - {"manifest", "matrix", "legs"}:
                    raise ValueError("Staging case requires manifest and optional matrix OR legs.")
                if "matrix" in case and "legs" in case:
                    raise ValueError("Choose matrix OR sparse legs, not both.")
                route = RouteManifest.from_dict(json.loads((root / case["manifest"]).read_text(encoding="utf-8")))
                if route.split not in _TRAINING_SPLITS:
                    raise ValueError(f"Route {route.route_id} cannot enter staging with split={route.split!r}.")
                if route.source_kind == "fixture":
                    raise ValueError("Algorithm fixtures must not enter training tables.")
                identity = route.source_name, route.route_id
                if identity in seen:
                    raise ValueError(f"Duplicate route identity across staging cases: {identity}")
                seen.add(identity)
                common = _route_fields(route)
                counts[f"routes_{route.split}"] += 1
                node = {route.depot.node_id: (route.depot.lat, route.depot.lng, None, 1),
                        **{s.stop_id: (s.lat, s.lng, s.zone_id, 0) for s in route.stops}}
                edges = ()
                if "matrix" in case:
                    matrix = TravelMatrix.from_dict(json.loads((root / case["matrix"]).read_text(encoding="utf-8")))
                    edges = _edge_rows(route, matrix, max_pairs_per_origin, seed)
                elif "legs" in case:
                    edges = _sparse_edge_rows(route, root / case["legs"])
                for origin, target, seconds, kind, name in edges:
                    a, b = node[origin], node[target]
                    travel_writer.writerow(dict(common, from_stop_id=origin, to_stop_id=target,
                                                from_lat=a[0], from_lng=a[1], to_lat=b[0], to_lng=b[1],
                                                from_zone=a[2], to_zone=b[2], from_is_depot=a[3], to_is_depot=b[3],
                                                target_transit_time_seconds=seconds, label_source_kind=kind,
                                                label_source_name=name))
                    counts[f"travel_pairs_{route.split}"] += 1
                    source_counts[kind] += 1
                for stop in route.stops:
                    row = dict(common, stop_id=stop.stop_id, lat=stop.lat, lng=stop.lng,
                               zone_id=stop.zone_id, packages=stop.packages, volume_cm3=stop.volume_cm3,
                               max_pkg_volume_cm3=stop.max_pkg_volume_cm3, has_time_window=stop.has_time_window)
                    for label_type, label, writer in (("planned", stop.planned_service_seconds, planned_writer),
                                                       ("observed", stop.observed_service_seconds, observed_writer)):
                        if label is None:
                            counts[f"missing_{label_type}_service_{route.split}"] += 1
                            continue
                        writer.writerow(dict(row, target_service_seconds=label, label_type=label_type))
                        counts[f"{label_type}_service_{route.split}"] += 1
        summary = {
            "schema_version": 1, "counts": dict(counts), "travel_label_sources": dict(source_counts),
            "seed": seed, "train_max_random_pairs_per_origin": max_pairs_per_origin,
            "notes": [
                "Staging data only. No encoders, historical features or models fitted.",
                "Supplied/simulated/network-estimated and actually observed labels are distinguishable; decide whether and how to use each.",
                "Planned and observed service labels are separate targets.",
                "Full validation/test matrices are not sampled; sparse labels remain sparse.",
                "Route identities are disjoint; aliases across source names require manual review.",
            ],
        }
        (temp_dir / "summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        if output_dir.exists():
            raise FileExistsError(f"Staging output already exists: {output_dir}")
        temp_dir.rename(output_dir)
        return summary
    except BaseException:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise
