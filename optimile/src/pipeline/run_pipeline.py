from __future__ import annotations

import argparse
import importlib.util
import sys
from pathlib import Path
from typing import Any, Dict, List

from .evaluate_e2e import build_e2e_report, save_reports
from .paths import OptiMilePaths, build_paths, check_required_artifacts, load_config
from .tracker import configure_mlflow, list_experiments, log_run_summary


def _load_src_module(module_name: str, file_path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(module_name, str(file_path))
    if spec is None or spec.loader is None:
        raise ImportError(
            f"Could not load module '{module_name}' from {file_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def run_prepare_data(paths: OptiMilePaths) -> None:
    prep_file = paths.repo_root / "src" / "prepare_data.py"
    if not prep_file.exists():
        raise FileNotFoundError(f"Missing prepare_data.py at {prep_file}")
    mod = _load_src_module("optimile_prepare_data", prep_file)
    if hasattr(mod, "PROCESSED_DIR"):
        mod.PROCESSED_DIR = paths.processed_dataset_dir
        paths.processed_dataset_dir.mkdir(parents=True, exist_ok=True)
    if hasattr(mod, "RAW_DIR"):
        mod.RAW_DIR = paths.raw_inputs_dir
    mod.main()


def run_verify_data(paths: OptiMilePaths) -> None:
    verify_file = paths.repo_root / "src" / "verify_data.py"
    if not verify_file.exists():
        raise FileNotFoundError(f"Missing verify_data.py at {verify_file}")
    mod = _load_src_module("optimile_verify_data", verify_file)
    if hasattr(mod, "PROCESSED_DIR"):
        mod.PROCESSED_DIR = paths.processed_dataset_dir
    mod.verify_tier1()
    mod.verify_tier2()


def parse_args(argv: List[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Orchestrate OptiMile verification, MLflow tracking, and E2E evaluation."
    )
    parser.add_argument(
        "--prepare",
        action="store_true",
        help="Run src/prepare_data.py before verification (off by default).",
    )
    parser.add_argument(
        "--skip-verify",
        action="store_true",
        help="Skip src/verify_data.py (useful when only artifacts/MLflow are cached locally).",
    )
    parser.add_argument(
        "--skip-tracker",
        action="store_true",
        help="Skip MLflow configuration and run logging.",
    )
    parser.add_argument(
        "--skip-eval",
        action="store_true",
        help="Skip E2E report generation.",
    )
    parser.add_argument(
        "--experiment",
        default="optimile_pipeline",
        help="MLflow experiment name.",
    )
    parser.add_argument(
        "--strict-artifacts",
        action="store_true",
        help="Exit with non-zero status if any expected artifact file is missing.",
    )
    return parser.parse_args(argv)


def main(argv: List[str] | None = None) -> int:
    args = parse_args(argv)
    cfg = load_config()
    p = build_paths(config=cfg, create_missing_dirs=True)

    print(f"[INFO] Repo root:      {p.repo_root}")
    print(
        f"[INFO] Workspace dir:  {p.workspace_dir} (exists={p.workspace_dir.exists()})")
    print(
        f"[INFO] MLflow DB:      {p.mlflow_db_path} (exists={p.mlflow_db_path.exists()})")

    if args.prepare:
        print("[STEP] Running prepare_data.py...")
        run_prepare_data(p)

    # Check artifacts after optional preparation so the status is not stale.
    missing = check_required_artifacts(p, cfg)
    if missing:
        print(f"[WARN] Missing artifacts: {missing}")
        if args.strict_artifacts:
            return 2

    if not args.skip_verify:
        required_parquets = tuple(
            p.processed_dataset_dir / f"tier{tier}_{split}.parquet"
            for tier in (1, 2)
            for split in ("train", "val", "test")
        )
        parquet_ready = all(path.is_file() for path in required_parquets)
        if not parquet_ready:
            print(
                f"[WARN] Parquet files not found under {p.processed_dataset_dir}; "
                "skipping verify_data (pass --prepare to build or --skip-verify to silence)."
            )
        else:
            print("[STEP] Running verify_data.py...")
            run_verify_data(p)

    client = None
    if not args.skip_tracker:
        print("[STEP] Configuring MLflow tracker...")
        client = configure_mlflow(paths=p, experiment_name=args.experiment)
        exps = list_experiments(p)
        print(f"[INFO] Experiments ({len(exps)}): {list(exps.keys())}")

    report: Dict[str, Any] | None = None
    saved_reports: Dict[str, Path] = {}
    if not args.skip_eval:
        print("[STEP] Building E2E evaluation report...")
        report = build_e2e_report(paths=p, config=cfg)
        saved_reports = save_reports(report, p)
        print(f"[INFO] JSON report: {saved_reports['json']}")
        print(f"[INFO] MD report:   {saved_reports['markdown']}")

        if not args.skip_tracker and client is not None:
            hb = report["headline_benchmarks"]
            run_id = log_run_summary(
                run_name="run_pipeline_e2e",
                params={
                    "dataset_version": report["dataset_version"],
                    "missing_artifacts_count": sum(len(v) for v in missing.values()),
                },
                metrics={
                    **({"primary_gain_pct": float(hb["primary_gain_pct"])}
                       if hb.get("primary_gain_pct") is not None else {}),
                    **({"e2e_sanity_check_gap_pct": float(hb["e2e_sanity_check"]["gap_pct"])}
                       if hb["e2e_sanity_check"].get("gap_pct") is not None else {}),
                    "tier3_route_results_rows": float(
                        report["artifacts_summary"]["tier3_route_results_rows"]
                    ),
                },
                artifact_paths=[saved_reports["json"],
                                saved_reports["markdown"]],
                experiment_name=args.experiment,
                paths=p,
            )
            print(f"[INFO] Logged MLflow run_id: {run_id}")

    final_missing = check_required_artifacts(p, cfg)
    if final_missing:
        print(f"[WARN] Pipeline finished with missing artifacts: {final_missing}")
    if not args.skip_verify:
        required_parquets = tuple(
            p.processed_dataset_dir / f"tier{tier}_{split}.parquet"
            for tier in (1, 2)
            for split in ("train", "val", "test")
        )
        if not all(path.is_file() for path in required_parquets):
            print("[WARN] Data verification was not completed because required Parquet files are unavailable.")
            print("[DONE] Pipeline orchestration completed with warnings.")
            return 1

    print("[DONE] Pipeline orchestration completed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
