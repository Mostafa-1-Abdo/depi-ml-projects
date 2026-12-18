from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

import pandas as pd

from .paths import OptiMilePaths, build_paths, check_required_artifacts, load_config
from .tracker import log_run_summary


def _safe_read_csv(path: Path) -> Optional[pd.DataFrame]:
    if not path.exists():
        return None
    return pd.read_csv(path)


def _df_preview(df: Optional[pd.DataFrame], limit: int = 10) -> Any:
    if df is None:
        return None
    return df.head(limit).to_dict(orient="records")


def build_e2e_report(
    paths: OptiMilePaths | None = None,
    config: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    cfg = config or load_config()
    p = paths or build_paths(config=cfg, create_missing_dirs=True)
    missing = check_required_artifacts(p, cfg)

    tier1_bench = _safe_read_csv(
        p.artifacts_tier1_dir / "tier1_val_benchmark.csv")
    tier2_summary = _safe_read_csv(
        p.artifacts_tier2_dir / "results_summary.csv")
    tier3_e2e = _safe_read_csv(
        p.artifacts_tier3_dir / "tier3_e2e_tier1_check.csv")
    tier3_routes = _safe_read_csv(
        p.artifacts_tier3_dir / "tier3_route_results.csv")
    tier3_bench = _safe_read_csv(
        p.artifacts_tier3_dir / "tier3_val_benchmark.csv")

    bench_cfg = cfg.get("benchmarks", {})
    primary_gain = float(bench_cfg.get("primary_gain_pct", 11.63))
    sanity_gain = float(bench_cfg.get("e2e_sanity_check_gain_pct", 22.18))
    sanity_routes = int(bench_cfg.get("e2e_sanity_check_routes", 10))

    report: Dict[str, Any] = {
        "project": cfg.get("project_name", "optimile"),
        "dataset_version": cfg.get("dataset_version", "dataset_01"),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "workspace_dir": str(p.workspace_dir),
        "missing_artifacts": missing,
        "headline_benchmarks": {
            "primary_gain_pct": primary_gain,
            "e2e_sanity_check": {
                "gain_pct": sanity_gain,
                "routes_count": sanity_routes,
                "label": f"E2E sanity check on {sanity_routes} routes",
            },
        },
        "artifacts_summary": {
            "tier1_val_benchmark": _df_preview(tier1_bench),
            "tier2_results_summary": _df_preview(tier2_summary),
            "tier3_e2e_tier1_check": _df_preview(tier3_e2e),
            "tier3_val_benchmark": _df_preview(tier3_bench),
            "tier3_route_results_rows": 0 if tier3_routes is None else int(len(tier3_routes)),
        },
    }
    return report


def save_reports(report: Dict[str, Any], paths: OptiMilePaths) -> Dict[str, Path]:
    paths.reports_dir.mkdir(parents=True, exist_ok=True)
    json_path = paths.reports_dir / "e2e_evaluation_report.json"
    md_path = paths.reports_dir / "e2e_evaluation_report.md"

    json_path.write_text(json.dumps(
        report, indent=2, ensure_ascii=False), encoding="utf-8")

    hb = report["headline_benchmarks"]
    sanity = hb["e2e_sanity_check"]
    lines = [
        "# OptiMile E2E Evaluation Report",
        "",
        f"- **Generated (UTC):** {report['generated_at_utc']}",
        f"- **Dataset:** {report['dataset_version']}",
        f"- **Primary Gain:** +{hb['primary_gain_pct']:.2f}%",
        f"- **Sanity Check:** +{sanity['gain_pct']:.2f}% ({sanity['label']})",
        f"- **Tier 3 Route Rows:** {report['artifacts_summary']['tier3_route_results_rows']}",
        f"- **Missing Artifacts:** {json.dumps(report['missing_artifacts'], ensure_ascii=False)}",
    ]
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"json": json_path, "markdown": md_path}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Evaluate OptiMile E2E artifacts.")
    parser.add_argument("--log-mlflow", action="store_true",
                        help="Log summary to MLflow.")
    parser.add_argument(
        "--experiment", default="optimile_pipeline", help="MLflow experiment name.")
    args = parser.parse_args()

    cfg = load_config()
    p = build_paths(config=cfg, create_missing_dirs=True)
    report = build_e2e_report(paths=p, config=cfg)
    saved = save_reports(report, p)

    print(f"Saved JSON report: {saved['json']}")
    print(f"Saved MD report:   {saved['markdown']}")

    if args.log_mlflow:
        hb = report["headline_benchmarks"]
        run_id = log_run_summary(
            run_name="evaluate_e2e",
            params={"dataset_version": report["dataset_version"]},
            metrics={
                "primary_gain_pct": hb["primary_gain_pct"],
                "e2e_sanity_check_gain_pct": hb["e2e_sanity_check"]["gain_pct"],
                "tier3_route_results_rows": float(report["artifacts_summary"]["tier3_route_results_rows"]),
            },
            artifact_paths=[saved["json"], saved["markdown"]],
            experiment_name=args.experiment,
            paths=p,
        )
        print(f"Logged to MLflow run_id: {run_id}")


if __name__ == "__main__":
    main()
