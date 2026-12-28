from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List

import yaml

ENV_DRIVE_ROOT = "OPTIMILE_DRIVE_ROOT"


@dataclass(frozen=True)
class OptiMilePaths:
    repo_root: Path
    drive_root: Path
    workspace_dir: Path
    raw_inputs_dir: Path
    processed_dataset_dir: Path
    artifacts_tier1_dir: Path
    artifacts_tier2_dir: Path
    artifacts_tier3_dir: Path
    mlruns_dir: Path
    mlflow_db_path: Path
    reports_dir: Path


def pipeline_dir() -> Path:
    return Path(__file__).resolve().parent


def repo_root() -> Path:
    # src/pipeline/paths.py -> optimile/
    return pipeline_dir().parent.parent


def load_config(config_path: Path | None = None) -> Dict[str, Any]:
    path = config_path or (pipeline_dir() / "config.yaml")
    with path.open("r", encoding="utf-8") as handle:
        return yaml.safe_load(handle) or {}


def _is_colab() -> bool:
    return Path("/content/drive").exists() or "COLAB_RELEASE_TAG" in os.environ


def resolve_drive_root(config: Dict[str, Any] | None = None) -> Path:
    cfg = config if config is not None else load_config()
    root = repo_root()

    # 1. Explicit override via environment variable
    env_override = os.environ.get(ENV_DRIVE_ROOT, "").strip()
    if env_override:
        return Path(env_override).expanduser().resolve()

    # 2. Prefer local data or artifacts, not the tracked empty workspace/.gitkeep.
    drive_cfg = cfg.get("drive", {})
    rel = cfg.get("paths", {})
    workspace_rel = rel.get("workspace_rel", drive_cfg.get("workspace_rel", "workspace"))
    local_data_dirs = (
        root / rel.get("raw_inputs_rel", "data/raw/model_build_inputs"),
        root / rel.get("processed_dataset_rel", "data/processed/dataset_01"),
        *(root / rel.get(f"artifacts_tier{tier}_rel", f"{workspace_rel}/artifacts/tier{tier}")
          for tier in (1, 2, 3)),
    )
    if any(
        directory.is_dir()
        and any(item.is_file() and item.name != ".gitkeep" for item in directory.iterdir())
        for directory in local_data_dirs
    ):
        return root

    # 3. Environment-specific candidates (Colab vs Windows Drive Desktop / local cache)
    candidates = (
        drive_cfg.get("colab_candidates", [])
        if _is_colab()
        else drive_cfg.get("windows_candidates", []) + drive_cfg.get("local_candidates", [])
    )
    for candidate in candidates:
        p = Path(candidate).expanduser()
        if p.is_dir():
            return p.resolve()

    return root


def build_paths(
    config_path: Path | None = None,
    *,
    config: Dict[str, Any] | None = None,
    create_missing_dirs: bool = False,
) -> OptiMilePaths:
    """Build paths from a YAML file or an already-loaded configuration."""
    if config_path is not None and config is not None:
        raise ValueError("Pass either config_path or config, not both.")
    cfg = config if config is not None else load_config(config_path)
    root = repo_root()
    drive_root = resolve_drive_root(cfg)
    rel = cfg.get("paths", {})

    workspace_rel = rel.get("workspace_rel", cfg.get("drive", {}).get("workspace_rel", "workspace"))
    workspace_dir = drive_root / workspace_rel
    paths = OptiMilePaths(
        repo_root=root,
        drive_root=drive_root,
        workspace_dir=workspace_dir,
        raw_inputs_dir=drive_root / rel.get("raw_inputs_rel", "data/raw/model_build_inputs"),
        processed_dataset_dir=drive_root / rel.get("processed_dataset_rel", "data/processed/dataset_01"),
        artifacts_tier1_dir=drive_root / rel.get("artifacts_tier1_rel", f"{workspace_rel}/artifacts/tier1"),
        artifacts_tier2_dir=drive_root / rel.get("artifacts_tier2_rel", f"{workspace_rel}/artifacts/tier2"),
        artifacts_tier3_dir=drive_root / rel.get("artifacts_tier3_rel", f"{workspace_rel}/artifacts/tier3"),
        mlruns_dir=drive_root / rel.get("mlruns_rel", f"{workspace_rel}/mlruns"),
        mlflow_db_path=drive_root / rel.get("mlflow_db_rel", f"{workspace_rel}/mlflow.db"),
        reports_dir=drive_root / rel.get("reports_rel", f"{workspace_rel}/reports"),
    )

    if create_missing_dirs:
        for directory in (
            paths.workspace_dir,
            paths.artifacts_tier1_dir,
            paths.artifacts_tier2_dir,
            paths.artifacts_tier3_dir,
            paths.mlruns_dir,
            paths.reports_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)

    return paths


def check_required_artifacts(
    paths: OptiMilePaths,
    config: Dict[str, Any] | None = None,
) -> Dict[str, List[str]]:
    cfg = config if config is not None else load_config()
    expected = cfg.get("artifacts", {})
    tier_dirs = {
        "tier1": paths.artifacts_tier1_dir,
        "tier2": paths.artifacts_tier2_dir,
        "tier3": paths.artifacts_tier3_dir,
    }

    missing: Dict[str, List[str]] = {}
    for tier, base_dir in tier_dirs.items():
        tier_missing = [
            fname for fname in expected.get(tier, []) if not (base_dir / fname).exists()
        ]
        if tier_missing:
            missing[tier] = tier_missing
    return missing


if __name__ == "__main__":
    cfg = load_config()
    p = build_paths(create_missing_dirs=False)
    print(f"REPO_ROOT:      {p.repo_root}")
    print(f"DRIVE_ROOT:     {p.drive_root}")
    print(f"WORKSPACE_DIR:  {p.workspace_dir} (exists={p.workspace_dir.exists()})")
    print(f"MLFLOW_DB:      {p.mlflow_db_path} (exists={p.mlflow_db_path.exists()})")
    print(f"MLRUNS_DIR:     {p.mlruns_dir} (exists={p.mlruns_dir.exists()})")
    missing = check_required_artifacts(p, cfg)
    if missing:
        print("MISSING ARTIFACTS:", missing)
    else:
        print("ALL REQUIRED ARTIFACTS FOUND.")
