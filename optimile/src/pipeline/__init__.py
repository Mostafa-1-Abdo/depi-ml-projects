from __future__ import annotations

from typing import TYPE_CHECKING

from .evaluate_e2e import build_e2e_report, save_reports
from .paths import (
    ENV_DRIVE_ROOT,
    OptiMilePaths,
    build_paths,
    check_required_artifacts,
    load_config,
    pipeline_dir,
    repo_root,
    resolve_drive_root,
)

if TYPE_CHECKING:
    from .tracker import (
        configure_mlflow,
        list_experiments,
        log_run_summary,
        resolve_tracking_uri,
    )

_TRACKER_EXPORTS = {
    "configure_mlflow",
    "list_experiments",
    "log_run_summary",
    "resolve_tracking_uri",
}


def run_pipeline_main(*args, **kwargs):
    from .run_pipeline import main
    return main(*args, **kwargs)


def __getattr__(name: str):
    if name in _TRACKER_EXPORTS:
        from . import tracker
        return getattr(tracker, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "ENV_DRIVE_ROOT",
    "OptiMilePaths",
    "build_e2e_report",
    "build_paths",
    "check_required_artifacts",
    "configure_mlflow",
    "list_experiments",
    "load_config",
    "log_run_summary",
    "pipeline_dir",
    "repo_root",
    "resolve_drive_root",
    "resolve_tracking_uri",
    "run_pipeline_main",
    "save_reports",
]