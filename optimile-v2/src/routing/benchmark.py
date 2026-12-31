"""Evaluate candidate routes on an explicitly identified objective/reference matrix."""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Iterable

from src.localization.schema import RouteManifest, TravelMatrix

from .algorithms import DEFAULT_METHODS, METHODS, solve_method
from .local_search import tour_cost_raw
from .matrix_metrics import matrix_difference


def _saving(candidate, baseline):
    return None if baseline <= 0 else (baseline - candidate) * 100.0 / baseline


def _fingerprint(payload):
    data = json.dumps(payload, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def _summary(matrix):
    return {"source_kind": matrix.source_kind, "source_name": matrix.source_name, "unit": "seconds",
            "sha256": _fingerprint(matrix.to_dict())}


def benchmark_route(
    manifest: RouteManifest, objective_matrix: TravelMatrix, *,
    reference_matrix: TravelMatrix | None = None,
    methods: Iterable[str] = DEFAULT_METHODS, artifacts_dir: str | Path | None = None,
    seed: int = 42, ortools_seconds: int = 2,
) -> dict:
    """If a reference is supplied, run each method on both matrices and recost.

    The reference gap compares paths proposed by the same strategy under the two
    matrices, evaluated on the reference. It need not be positive for heuristics.
    A driver baseline is reported only when an explicit driver order is supplied.
    """
    methods = tuple(methods)
    if not methods or len(set(methods)) != len(methods) or any(method not in METHODS for method in methods):
        raise ValueError("Select unique supported benchmark methods.")
    if "ppo" in methods and artifacts_dir is None:
        raise ValueError("Select a trusted artifacts directory when requesting PPO.")
    objective = objective_matrix.aligned(manifest.node_ids)
    reference = None if reference_matrix is None else reference_matrix.aligned(manifest.node_ids)
    node_index = {node: i for i, node in enumerate(manifest.node_ids)}
    driver = None if manifest.driver_order is None else [node_index[node] for node in manifest.driver_order]

    def run(method, matrix):
        start = time.perf_counter()
        seq, metadata = solve_method(method, manifest, matrix, artifacts_dir=artifacts_dir,
                                     seed=seed, ortools_seconds=ortools_seconds)
        elapsed = time.perf_counter() - start
        return seq, float(elapsed), metadata

    input_order = list(range(len(manifest.node_ids)))
    scores = []
    for method in methods:
        seq, elapsed, metadata = run(method, objective)
        objective_cost = tour_cost_raw(seq, objective.values)
        input_cost = tour_cost_raw(input_order, objective.values)
        driver_cost = None if driver is None else tour_cost_raw(driver, objective.values)
        row = {
            "method": method, "sequence": [manifest.node_ids[i] for i in seq],
            "objective_drive_seconds": objective_cost,
            "objective_saving_vs_input_pct": _saving(objective_cost, input_cost),
            "objective_saving_vs_driver_pct": None if driver_cost is None else _saving(objective_cost, driver_cost),
            "elapsed_seconds": elapsed, "metadata": metadata,
        }
        if reference is not None:
            ref_seq, ref_elapsed, _ = run(method, reference)
            recost = tour_cost_raw(seq, reference.values)
            ref_cost = tour_cost_raw(ref_seq, reference.values)
            ref_driver = None if driver is None else tour_cost_raw(driver, reference.values)
            row.update(
                reference_drive_seconds=recost,
                reference_optimized_drive_seconds=ref_cost,
                reference_optimized_sequence=[manifest.node_ids[i] for i in ref_seq],
                reference_optimization_elapsed_seconds=ref_elapsed,
                reference_gap_pct=None if ref_cost <= 0 else (recost - ref_cost) * 100.0 / ref_cost,
                reference_saving_vs_driver_pct=None if ref_driver is None else _saving(recost, ref_driver),
            )
        scores.append(row)

    # Labels do not enter either optimization pass; totals are available only when
    # every stop has a planned service label (not an actual dwell measurement).
    labels = [stop.planned_service_seconds for stop in manifest.stops]
    planned_total = sum(labels) if all(label is not None for label in labels) else None
    for row in scores:
        row["planned_service_seconds"] = planned_total
        row["objective_total_with_planned_service_seconds"] = (
            None if planned_total is None else row["objective_drive_seconds"] + planned_total
        )

    return {
        "schema_version": 1, "route_id": manifest.route_id, "source_kind": manifest.source_kind,
        "source_name": manifest.source_name, "dataset_split": manifest.split,
        "depot": manifest.depot.code, "delivery_stops": len(manifest.stops),
        "manifest_sha256": _fingerprint(manifest.to_dict()),
        "objective_matrix": _summary(objective),
        "reference_matrix": None if reference is None else _summary(reference),
        "matrix_difference": None if reference is None else matrix_difference(objective, reference),
        "seed": seed, "driver_order_available": driver is not None, "results": scores,
        "scope": "Single vehicle, static directed matrix, open route; no hard time-window constraints.",
        "interpretation": "Matrix-based costs, not measured fleet savings. Reference scores use the supplied reference only. Reference gaps compare solutions from the same method; heuristic reference solutions are not guarantees of optimality.",
        "timing": "Wall-clock solver time includes first-use model loading for PPO; no peak memory measurement.",
    }
