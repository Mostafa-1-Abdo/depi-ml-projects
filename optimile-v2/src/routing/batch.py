"""Route-level aggregation without mixing incompatible evaluation cohorts."""
from __future__ import annotations

import math
from collections import defaultdict
from statistics import fmean


def aggregate_benchmarks(reports) -> list[dict]:
    """Group reports by provenance, split, matrix source and strategy.

    Reference gaps and savings are unweighted route means, with explicit sample
    counts. A missing reference or driver baseline is never replaced by zero.
    """
    groups = defaultdict(list)
    seen = set()
    for report in reports:
        identity = (report["source_kind"], report["source_name"], report["route_id"])
        if identity in seen:
            raise ValueError(f"Duplicate route in benchmark batch: {identity}")
        seen.add(identity)
        objective = report["objective_matrix"]
        reference = report["reference_matrix"] or {}
        for row in report["results"]:
            key = (*identity[:2], report["dataset_split"], objective["source_kind"], objective["source_name"],
                   reference.get("source_kind"), reference.get("source_name"), row["method"])
            groups[key].append(row)

    measures = (
        "objective_drive_seconds", "objective_saving_vs_input_pct", "objective_saving_vs_driver_pct",
        "reference_drive_seconds", "reference_optimized_drive_seconds", "reference_gap_pct",
        "reference_saving_vs_driver_pct", "elapsed_seconds",
    )
    result = []
    fields = ("source_kind", "source_name", "dataset_split", "objective_source_kind",
              "objective_source_name", "reference_source_kind", "reference_source_name", "method")
    for key, rows in groups.items():
        entry = dict(zip(fields, key))
        entry["route_count"] = len(rows)
        metrics = {}
        for measure in measures:
            values = [row[measure] for row in rows if row.get(measure) is not None]
            metrics[measure] = {"mean": fmean(values) if values else None, "route_count": len(values)}
        entry["route_means"] = metrics
        result.append(entry)
    return result


def aggregate_matrix_differences(reports) -> list[dict]:
    """Pool directed-edge error metrics without weighting by number of methods."""
    groups = defaultdict(list)
    for report in reports:
        if report.get("matrix_difference") is None:
            continue
        objective, reference = report["objective_matrix"], report["reference_matrix"]
        key = (report["source_kind"], report["source_name"], report["dataset_split"],
               objective["source_kind"], objective["source_name"],
               reference["source_kind"], reference["source_name"])
        groups[key].append(report["matrix_difference"])
    fields = ("source_kind", "source_name", "dataset_split", "objective_source_kind",
              "objective_source_name", "reference_source_kind", "reference_source_name")
    result = []
    for key, rows in groups.items():
        n = sum(row["directed_edge_count"] for row in rows)
        def weighted(metric, square=False):
            return sum(row["directed_edge_count"] * (row[metric] ** 2 if square else row[metric])
                       for row in rows) / n
        result.append({
            **dict(zip(fields, key)), "route_count": len(rows), "directed_edge_count": n,
            "mean_route_mae_seconds": fmean(row["mae_seconds"] for row in rows),
            "pooled_edge_mae_seconds": weighted("mae_seconds"),
            "pooled_edge_rmse_seconds": math.sqrt(weighted("rmse_seconds", square=True)),
            "pooled_edge_mean_signed_error_seconds": weighted("mean_signed_error_seconds"),
        })
    return result
