"""Artifact-free localization and routing research CLI."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from src.routing.algorithms import DEFAULT_METHODS, METHODS
from src.routing.benchmark import benchmark_route
from src.routing.batch import aggregate_benchmarks, aggregate_matrix_differences

from .adapters import (adapt_amazon_matrix, adapt_amazon_route, load_manifest_csv,
                       load_matrix_csv, read_json_route)
from .audit import audit_manifests
from .depots import load_depots
from .schema import MATRIX_SOURCES, ROUTE_SOURCES, SPLITS, RouteManifest, TravelMatrix


def read_json(path) -> dict:
    with Path(path).open(encoding="utf-8-sig") as handle:
        return json.load(handle)


def write_json(data, path=None):
    serialized = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    if path is None:
        print(serialized, end="")
    else:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        # Outputs are research artifacts; prevent accidentally replacing input or prior runs.
        with path.open("x", encoding="utf-8") as handle:
            handle.write(serialized)
        print(f"Wrote {path}", file=sys.stderr)


def make_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    csv_cmd = commands.add_parser("import-csv", help="Normalize a route manifest CSV.")
    csv_cmd.add_argument("--csv", required=True)
    csv_cmd.add_argument("--depots", help="Explicit custom depot registry JSON.")
    csv_cmd.add_argument("--depot-code")
    csv_cmd.add_argument("--route-id")
    csv_cmd.add_argument("--source-kind", required=True, choices=sorted(ROUTE_SOURCES))
    csv_cmd.add_argument("--source-name", required=True)
    csv_cmd.add_argument("--split", default="unspecified", choices=sorted(SPLITS))
    csv_cmd.add_argument("--departure-timezone")
    csv_cmd.add_argument("--out")

    bulk = commands.add_parser("import-bulk-csv", help="Normalize grouped multi-route CSVs with optional temporal splits.")
    bulk.add_argument("--csv", required=True)
    bulk.add_argument("--depots", required=True)
    bulk.add_argument("--source-kind", required=True, choices=sorted(ROUTE_SOURCES))
    bulk.add_argument("--source-name", required=True)
    bulk.add_argument("--train-end")
    bulk.add_argument("--validation-end")
    bulk.add_argument("--output-dir", required=True)
    bulk.set_defaults(out=None)

    matrix = commands.add_parser("import-matrix", help="Normalize a labeled travel-time matrix CSV in seconds.")
    matrix.add_argument("--csv", required=True)
    matrix.add_argument("--source-kind", required=True, choices=sorted(MATRIX_SOURCES))
    matrix.add_argument("--source-name", required=True)
    matrix.add_argument("--out")

    osrm = commands.add_parser("build-osrm-matrix", help="Build estimated travel times against a local OSRM service.")
    osrm.add_argument("--manifest", required=True)
    osrm.add_argument("--endpoint", default="http://127.0.0.1:5000")
    osrm.add_argument("--source-name", required=True, help="Map extract date and vehicle profile for provenance.")
    osrm.add_argument("--block-size", type=int, default=40)
    osrm.add_argument("--timeout", type=float, default=30)
    osrm.add_argument("--out", required=True)

    road_batch = commands.add_parser("build-osrm-batch", help="Build local OSRM matrices for a limited set of normalized routes.")
    road_batch.add_argument("--cases", required=True)
    road_batch.add_argument("--output-dir", required=True)
    road_batch.add_argument("--max-routes", required=True, type=int)
    road_batch.add_argument("--endpoint", default="http://127.0.0.1:5000")
    road_batch.add_argument("--source-name", required=True)
    road_batch.add_argument("--block-size", type=int, default=40)
    road_batch.add_argument("--timeout", type=float, default=30)
    road_batch.set_defaults(out=None)

    amazon = commands.add_parser("import-amazon", help="Extract one Amazon route from keyed JSON files.")
    amazon.add_argument("--route-id", required=True)
    amazon.add_argument("--routes", required=True)
    amazon.add_argument("--packages", required=True)
    amazon.add_argument("--actual-sequences")
    amazon.add_argument("--travel-times")
    amazon.add_argument("--matrix-out")
    amazon.add_argument("--split", default="unspecified", choices=sorted(SPLITS))
    amazon.add_argument("--out")


    audit = commands.add_parser("audit", help="Audit normalized route JSON/JSONL for coverage and split overlap.")
    audit.add_argument("paths", nargs="+")
    audit.add_argument("--out")
    audit.add_argument("--fail-on-duplicates", action="store_true")

    readiness = commands.add_parser("audit-cases", help="Audit matrix, target, time-window and split readiness per provenance cohort.")
    readiness.add_argument("--cases", required=True)
    readiness.add_argument("--fail-on-invalid", action="store_true")
    readiness.add_argument("--out")

    stage = commands.add_parser("stage-training", help="Export separate, provenance-aware training-stage tables.")
    stage.add_argument("--cases", required=True, help="JSON index of normalized route manifests and optional matrix or sparse legs.")
    stage.add_argument("--output-dir", required=True)
    stage.add_argument("--max-pairs-per-origin", type=int)
    stage.add_argument("--seed", type=int, default=42)
    stage.set_defaults(out=None)

    schedule = commands.add_parser("evaluate-schedule", help="Check arrival, waiting and time-window lateness for a supplied route order.")
    schedule.add_argument("--manifest", required=True)
    schedule.add_argument("--matrix", required=True)
    schedule.add_argument("--sequence", required=True, help="JSON array of node IDs, starting at the depot.")
    schedule.add_argument("--service-source", choices=["planned", "observed"], default="planned")
    schedule.add_argument("--assumed-service-seconds", type=float)
    schedule.add_argument("--out")

    windows = commands.add_parser("solve-time-windows", help="Optional single-vehicle OR-Tools baseline with hard delivery windows.")
    windows.add_argument("--manifest", required=True)
    windows.add_argument("--matrix", required=True)
    windows.add_argument("--assumed-service-seconds", type=float)
    windows.add_argument("--time-limit-seconds", type=int, default=5)
    windows.add_argument("--out")

    impact = commands.add_parser("estimate-impact", help="Translate benchmark driving-time differences into an explicit cost scenario.")
    impact.add_argument("--report", required=True, help="Single-route or batch benchmark JSON.")
    impact.add_argument("--baseline-method", required=True, choices=METHODS)
    impact.add_argument("--candidate-method", required=True, choices=METHODS)
    impact.add_argument("--currency", required=True)
    impact.add_argument("--avoidable-cost-per-drive-hour", required=True, type=float)
    impact.add_argument("--runs-per-period", type=int)
    impact.add_argument("--scoring", choices=["auto", "objective", "reference"], default="auto")
    impact.add_argument("--out")

    fleet = commands.add_parser("solve-fleet", help="Experimental common-depot multi-vehicle assignment and routing.")
    fleet.add_argument("--manifest", required=True)
    fleet.add_argument("--matrix", required=True)
    fleet.add_argument("--vehicles", required=True, help="JSON array of vehicle_id and capacity_cm3 objects.")
    fleet.add_argument("--capacity-only", action="store_true", help="Explicitly ignore delivery windows and service times.")
    fleet.add_argument("--assumed-service-seconds", type=float)
    fleet.add_argument("--time-limit-seconds", type=int, default=5)
    fleet.add_argument("--out")

    fleet_bench = commands.add_parser("compare-fleet", help="Compare validated multi-vehicle solver against simple greedy assignment.")
    fleet_bench.add_argument("--manifest", required=True)
    fleet_bench.add_argument("--matrix", required=True)
    fleet_bench.add_argument("--vehicles", required=True)
    fleet_bench.add_argument("--capacity-only", action="store_true")
    fleet_bench.add_argument("--assumed-service-seconds", type=float)
    fleet_bench.add_argument("--time-limit-seconds", type=int, default=5)
    fleet_bench.add_argument("--out")

    bench = commands.add_parser("benchmark", help="Optimize and evaluate supplied directed matrices.")
    bench.add_argument("--manifest", required=True)
    bench.add_argument("--matrix", required=True)
    bench.add_argument("--reference-matrix")
    batch = commands.add_parser("benchmark-batch", help="Evaluate a JSON index of routes and aggregate by cohort.")
    batch.add_argument("--cases", required=True, help="JSON array with manifest, matrix and optional reference_matrix paths.")
    for command in (bench, batch):
        command.add_argument("--methods", nargs="+", choices=METHODS, default=DEFAULT_METHODS)
        command.add_argument("--ppo-artifacts-dir", help="Explicit trusted V2 Tier 3 model directory.")
        command.add_argument("--seed", type=int, default=42)
        command.add_argument("--ortools-seconds", type=int, default=2)
        command.add_argument("--out")
    return parser


def _iter_manifests(paths):
    for path in paths:
        if Path(path).suffix.lower() == ".jsonl":
            with Path(path).open(encoding="utf-8-sig") as handle:
                for line_no, line in enumerate(handle, 1):
                    if line.strip():
                        try:
                            yield RouteManifest.from_dict(json.loads(line))
                        except (ValueError, TypeError) as exc:
                            raise ValueError(f"{path}:{line_no}: {exc}") from exc
        else:
            yield RouteManifest.from_dict(read_json(path))


def _run_case(manifest_path, matrix_path, reference_path, args):
    manifest = RouteManifest.from_dict(read_json(manifest_path))
    matrix = TravelMatrix.from_dict(read_json(matrix_path))
    reference = TravelMatrix.from_dict(read_json(reference_path)) if reference_path else None
    return benchmark_route(manifest, matrix, reference_matrix=reference, methods=args.methods,
                           artifacts_dir=args.ppo_artifacts_dir, seed=args.seed, ortools_seconds=args.ortools_seconds)


def main(argv=None) -> int:
    args = make_parser().parse_args(argv)
    try:
        if args.command == "import-csv":
            data = load_manifest_csv(args.csv, source_kind=args.source_kind, source_name=args.source_name,
                                     depots=load_depots(args.depots), depot_code=args.depot_code,
                                     route_id=args.route_id, split=args.split,
                                     departure_timezone=args.departure_timezone).to_dict()
        elif args.command == "import-bulk-csv":
            from .bulk import export_bulk_csv
            data = export_bulk_csv(args.csv, args.output_dir, depots=load_depots(args.depots),
                                   source_kind=args.source_kind, source_name=args.source_name,
                                   train_end=args.train_end, validation_end=args.validation_end)
        elif args.command == "import-matrix":
            data = load_matrix_csv(args.csv, source_kind=args.source_kind, source_name=args.source_name).to_dict()
        elif args.command == "build-osrm-matrix":
            from .road_network import build_osrm_matrix
            if Path(args.out).exists():
                raise FileExistsError(f"Output already exists: {args.out}")
            data = build_osrm_matrix(RouteManifest.from_dict(read_json(args.manifest)),
                                     endpoint=args.endpoint, source_name=args.source_name,
                                     block_size=args.block_size, timeout=args.timeout).to_dict()
        elif args.command == "build-osrm-batch":
            from .road_batch import export_road_cases
            data = export_road_cases(args.cases, args.output_dir, max_routes=args.max_routes,
                                     endpoint=args.endpoint, source_name=args.source_name,
                                     block_size=args.block_size, timeout=args.timeout)
        elif args.command == "import-amazon":
            if bool(args.travel_times) != bool(args.matrix_out):
                raise ValueError("--travel-times and --matrix-out must be provided together.")
            if args.out and args.matrix_out and Path(args.out).resolve() == Path(args.matrix_out).resolve():
                raise ValueError("Manifest and matrix outputs must be separate.")
            route = read_json_route(args.routes, args.route_id)
            packages = read_json_route(args.packages, args.route_id)
            sequence = read_json_route(args.actual_sequences, args.route_id) if args.actual_sequences else None
            manifest = adapt_amazon_route(args.route_id, route, packages, split=args.split, actual_sequence=sequence)
            data = manifest.to_dict()
            if args.travel_times:
                matrix = adapt_amazon_matrix(manifest, read_json_route(args.travel_times, args.route_id))
                # Check both paths before writing either output.
                for path in (args.out, args.matrix_out):
                    if path and Path(path).exists():
                        raise FileExistsError(f"Output already exists: {path}")
                write_json(matrix.to_dict(), args.matrix_out)
        elif args.command == "audit":
            data = audit_manifests(_iter_manifests(args.paths))
        elif args.command == "audit-cases":
            from .readiness import audit_cases
            data = audit_cases(args.cases)
        elif args.command == "stage-training":
            from .staging import export_staging
            data = export_staging(args.cases, args.output_dir, max_pairs_per_origin=args.max_pairs_per_origin, seed=args.seed)
        elif args.command == "evaluate-schedule":
            from src.routing.schedule import evaluate_schedule
            sequence = read_json(args.sequence)
            if not isinstance(sequence, list):
                raise ValueError("Sequence file must be a JSON array of node IDs.")
            data = evaluate_schedule(RouteManifest.from_dict(read_json(args.manifest)),
                                     TravelMatrix.from_dict(read_json(args.matrix)), sequence,
                                     service_source=args.service_source,
                                     assumed_service_seconds=args.assumed_service_seconds)
        elif args.command == "solve-time-windows":
            from src.routing.time_windows import solve_time_windows
            data = solve_time_windows(RouteManifest.from_dict(read_json(args.manifest)),
                                      TravelMatrix.from_dict(read_json(args.matrix)),
                                      assumed_service_seconds=args.assumed_service_seconds,
                                      time_limit_seconds=args.time_limit_seconds)
        elif args.command == "estimate-impact":
            from src.routing.impact import estimate_impact
            report = read_json(args.report)
            if not isinstance(report, dict):
                raise ValueError("Expected a single-route or batch benchmark JSON object.")
            data = estimate_impact(report.get("routes", [report]), baseline_method=args.baseline_method,
                                   candidate_method=args.candidate_method, currency=args.currency,
                                   avoidable_cost_per_drive_hour=args.avoidable_cost_per_drive_hour,
                                   runs_per_period=args.runs_per_period, scoring=args.scoring)
        elif args.command == "solve-fleet":
            from src.routing.fleet import solve_fleet
            data = solve_fleet(RouteManifest.from_dict(read_json(args.manifest)),
                               TravelMatrix.from_dict(read_json(args.matrix)), read_json(args.vehicles),
                               capacity_only=args.capacity_only, assumed_service_seconds=args.assumed_service_seconds,
                               time_limit_seconds=args.time_limit_seconds)
        elif args.command == "compare-fleet":
            from src.routing.fleet_benchmark import compare_fleet
            data = compare_fleet(RouteManifest.from_dict(read_json(args.manifest)),
                                 TravelMatrix.from_dict(read_json(args.matrix)), read_json(args.vehicles),
                                 capacity_only=args.capacity_only, assumed_service_seconds=args.assumed_service_seconds,
                                 time_limit_seconds=args.time_limit_seconds)
        elif args.command == "benchmark":
            data = _run_case(args.manifest, args.matrix, args.reference_matrix, args)
        else:
            cases = read_json(args.cases)
            if not isinstance(cases, list) or not cases:
                raise ValueError("Case index must be a nonempty JSON array.")
            root = Path(args.cases).resolve().parent
            reports = []
            for case in cases:
                if not isinstance(case, dict) or not {"manifest", "matrix"} <= set(case) or set(case) - {"manifest", "matrix", "reference_matrix"}:
                    raise ValueError("Case requires manifest, matrix, and optional reference_matrix paths.")
                reports.append(_run_case(root / case["manifest"], root / case["matrix"],
                                         root / case["reference_matrix"] if case.get("reference_matrix") else None, args))
            data = {"route_count": len(reports), "cohorts": aggregate_benchmarks(reports),
                    "matrix_cohorts": aggregate_matrix_differences(reports), "routes": reports}
        write_json(data, args.out)
        if args.command == "audit" and args.fail_on_duplicates and data["duplicate_identities"]:
            return 1
        if args.command == "audit-cases" and args.fail_on_invalid and (data["invalid_cases"] or data["duplicates"]):
            return 1
        return 0
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, ImportError) as exc:
        print(f"OptiMile localization: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
