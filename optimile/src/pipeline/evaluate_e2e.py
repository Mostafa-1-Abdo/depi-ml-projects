from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

import pandas as pd

from .paths import OptiMilePaths, build_paths, check_required_artifacts, load_config
from .tracker import log_run_summary


TIER3_PRIMARY_MODEL = "PPO_BestOfK_2opt_Oropt"


def _safe_read_csv(path: Path) -> Optional[pd.DataFrame]:
    """Read an evaluation artifact without hiding malformed CSV files."""
    if not path.exists():
        return None
    if path.stat().st_size == 0:
        raise ValueError(f"Evaluation artifact is empty: {path}")
    try:
        return pd.read_csv(path)
    except Exception as exc:
        raise ValueError(f"Could not read evaluation artifact {path}: {exc}") from exc


def _df_preview(df: Optional[pd.DataFrame], limit: int = 10) -> Any:
    if df is None:
        return None
    return df.head(limit).to_dict(orient="records")


def _numeric_mean(df: Optional[pd.DataFrame], column: str) -> Optional[float]:
    if df is None or column not in df.columns:
        return None
    values = pd.to_numeric(df[column], errors="coerce").dropna()
    return float(values.mean()) if not values.empty else None


def _numeric_sum(df: Optional[pd.DataFrame], column: str) -> Optional[float]:
    if df is None or column not in df.columns:
        return None
    values = pd.to_numeric(df[column], errors="coerce").dropna()
    return float(values.sum()) if not values.empty else None


def _primary_gain(tier3_bench: Optional[pd.DataFrame]) -> tuple[Optional[float], str]:
    """Read the optimized PPO-vs-driver gain from the benchmark artifact."""
    if tier3_bench is None:
        return None, "tier3_val_benchmark.csv unavailable"
    required = {"Model", "vs_Driver_%"}
    if not required.issubset(tier3_bench.columns):
        return None, f"missing columns: {sorted(required - set(tier3_bench.columns))}"

    candidates = tier3_bench[
        tier3_bench["Model"].astype(str).str.strip() == TIER3_PRIMARY_MODEL
    ].copy()
    if candidates.empty:
        return None, f"model row not found: {TIER3_PRIMARY_MODEL}"

    # Prefer validation rows if the artifact contains a split dimension.
    if "split" in candidates.columns:
        val = candidates[candidates["split"].astype(str).str.lower().isin({"val", "validation"})]
        if not val.empty:
            candidates = val

    values = pd.to_numeric(candidates["vs_Driver_%"], errors="coerce").dropna()
    if values.empty:
        return None, "optimized model has no numeric vs_Driver_% value"
    return float(values.mean()), f"tier3_val_benchmark.csv::{TIER3_PRIMARY_MODEL}::vs_Driver_%"


def _route_summary(routes: Optional[pd.DataFrame]) -> Dict[str, Any]:
    if routes is None:
        return {"rows": 0, "available": False, "metrics": {}}

    metric_columns = [
        "stops", "drive_h", "service_h", "total_h", "sd_vs_driver",
        "edge_overlap_pct", "first_stop_match", "zone_switches", "zone_revisits",
    ]
    metrics: Dict[str, Optional[float]] = {}
    for column in metric_columns:
        mean = _numeric_mean(routes, column)
        if mean is not None:
            metrics[f"mean_{column}"] = mean
    return {
        "rows": int(len(routes)),
        "available": True,
        "models": sorted(routes["model"].dropna().astype(str).unique().tolist())
        if "model" in routes.columns else [],
        "splits": sorted(routes["split"].dropna().astype(str).unique().tolist())
        if "split" in routes.columns else [],
        "metrics": metrics,
    }


def build_e2e_report(
    paths: OptiMilePaths | None = None,
    config: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    cfg = config if config is not None else load_config()
    p = paths or build_paths(config=cfg, create_missing_dirs=True)
    missing = check_required_artifacts(p, cfg)

    tier1_bench = _safe_read_csv(p.artifacts_tier1_dir / "tier1_val_benchmark.csv")
    tier2_summary = _safe_read_csv(p.artifacts_tier2_dir / "results_summary.csv")
    tier3_e2e = _safe_read_csv(p.artifacts_tier3_dir / "tier3_e2e_tier1_check.csv")
    tier3_routes = _safe_read_csv(p.artifacts_tier3_dir / "tier3_route_results.csv")
    tier3_bench = _safe_read_csv(p.artifacts_tier3_dir / "tier3_val_benchmark.csv")

    primary_gain, primary_source = _primary_gain(tier3_bench)
    cascading_gap = _numeric_mean(tier3_e2e, "Cascading_Gap_%")
    cascading_routes = 0 if tier3_e2e is None else int(
        pd.to_numeric(tier3_e2e.get("Cascading_Gap_%"), errors="coerce").notna().sum()
    ) if "Cascading_Gap_%" in tier3_e2e.columns else 0

    report: Dict[str, Any] = {
        "project": cfg.get("project_name", "optimile"),
        "dataset_version": cfg.get("dataset_version", "dataset_01"),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "workspace_dir": str(p.workspace_dir),
        "evaluation_status": "complete" if not missing else "partial",
        "missing_artifacts": missing,
        "headline_benchmarks": {
            "primary_gain_pct": primary_gain,
            "primary_gain_source": primary_source,
            "e2e_sanity_check": {
                "gap_pct": cascading_gap,
                # Compatibility with existing V1 report consumers; use gap_pct in new code.
                "gain_pct": cascading_gap,
                "routes_count": cascading_routes,
                "label": f"Mean cascading gap across {cascading_routes} available routes",
                "source": "tier3_e2e_tier1_check.csv::Cascading_Gap_%",
            },
        },
        "artifacts_summary": {
            "tier1_val_benchmark": _df_preview(tier1_bench),
            "tier2_results_summary": _df_preview(tier2_summary),
            "tier3_e2e_tier1_check": _df_preview(tier3_e2e),
            "tier3_val_benchmark": _df_preview(tier3_bench),
            "tier3_route_results_rows": 0 if tier3_routes is None else int(len(tier3_routes)),
            "tier3_route_summary": _route_summary(tier3_routes),
        },
        "data_quality": {
            "tier1_benchmark_available": tier1_bench is not None,
            "tier2_summary_available": tier2_summary is not None,
            "tier3_e2e_available": tier3_e2e is not None,
            "tier3_routes_available": tier3_routes is not None,
            "tier3_benchmark_available": tier3_bench is not None,
        },
    }
    return report


def save_reports(report: Dict[str, Any], paths: OptiMilePaths) -> Dict[str, Path]:
    paths.reports_dir.mkdir(parents=True, exist_ok=True)
    json_path = paths.reports_dir / "e2e_evaluation_report.json"
    md_path = paths.reports_dir / "e2e_evaluation_report.md"
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    hb = report["headline_benchmarks"]
    sanity = hb["e2e_sanity_check"]
    primary = hb.get("primary_gain_pct")
    cascading = sanity.get("gap_pct", sanity.get("gain_pct"))
    route_summary = report["artifacts_summary"].get("tier3_route_summary", {})

    def fmt(value: Any, suffix: str = "") -> str:
        return "N/A" if value is None else f"{float(value):.2f}{suffix}"

    lines = [
        "# OptiMile E2E Evaluation Report", "",
        f"- **Generated (UTC):** {report['generated_at_utc']}",
        f"- **Dataset:** {report['dataset_version']}",
        f"- **Evaluation status:** {report.get('evaluation_status', 'unknown')}",
        f"- **Primary gain vs driver:** {fmt(primary, '%')}",
        f"- **Mean cascading gap:** {fmt(cascading, '%')} ({sanity.get('routes_count', 0)} routes)",
        f"- **Tier 3 route rows:** {report['artifacts_summary']['tier3_route_results_rows']}",
        "", "## Route-level averages", "",
    ]
    for key, value in route_summary.get("metrics", {}).items():
        lines.append(f"- **{key}:** {fmt(value)}")
    lines.extend([
        "", "## Missing artifacts", "",
        "```json", json.dumps(report["missing_artifacts"], indent=2, ensure_ascii=False), "```", "",
        "> Metrics are computed from available CSV artifacts. Missing metrics are reported as N/A; no configured fallback benchmark values are substituted.",
    ])
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"json": json_path, "markdown": md_path}


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate OptiMile E2E artifacts.")
    parser.add_argument("--log-mlflow", action="store_true", help="Log summary to MLflow.")
    parser.add_argument("--experiment", default="optimile_pipeline", help="MLflow experiment name.")
    args = parser.parse_args()

    cfg = load_config()
    p = build_paths(config=cfg, create_missing_dirs=True)
    report = build_e2e_report(paths=p, config=cfg)
    saved = save_reports(report, p)
    print(f"Saved JSON report: {saved['json']}")
    print(f"Saved MD report:   {saved['markdown']}")

    if args.log_mlflow:
        hb = report["headline_benchmarks"]
        metrics: Dict[str, float] = {
            "tier3_route_results_rows": float(report["artifacts_summary"]["tier3_route_results_rows"]),
        }
        if hb.get("primary_gain_pct") is not None:
            metrics["primary_gain_pct"] = float(hb["primary_gain_pct"])
        if hb["e2e_sanity_check"].get("gap_pct") is not None:
            metrics["e2e_sanity_check_gap_pct"] = float(hb["e2e_sanity_check"]["gap_pct"])
        run_id = log_run_summary(
            run_name="evaluate_e2e",
            params={"dataset_version": report["dataset_version"], "evaluation_status": report["evaluation_status"]},
            metrics=metrics,
            artifact_paths=[saved["json"], saved["markdown"]],
            experiment_name=args.experiment,
            paths=p,
        )
        print(f"Logged to MLflow run_id: {run_id}")


if __name__ == "__main__":
    main()
