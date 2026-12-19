from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, Iterable, Optional

from .paths import OptiMilePaths, build_paths, load_config

if TYPE_CHECKING:
    from mlflow.tracking import MlflowClient


def resolve_tracking_uri(paths: OptiMilePaths | None = None) -> str:
    p = paths or build_paths(create_missing_dirs=False)
    if p.mlflow_db_path.exists():
        return f"sqlite:///{p.mlflow_db_path.resolve().as_posix()}"
    return p.mlruns_dir.resolve().as_uri()


def configure_mlflow(
    paths: OptiMilePaths | None = None,
    experiment_name: str = "optimile_pipeline",
) -> MlflowClient:
    import mlflow
    from mlflow.tracking import MlflowClient

    p = paths or build_paths(create_missing_dirs=False)
    uri = resolve_tracking_uri(p)

    mlflow.set_tracking_uri(uri)
    os.environ["MLFLOW_TRACKING_URI"] = uri

    client = MlflowClient(tracking_uri=uri)
    existing = client.get_experiment_by_name(experiment_name)
    if existing is None:
        p.mlruns_dir.mkdir(parents=True, exist_ok=True)
        client.create_experiment(
            name=experiment_name,
            artifact_location=p.mlruns_dir.resolve().as_uri(),
        )
    mlflow.set_experiment(experiment_name)
    return client


def list_experiments(paths: OptiMilePaths | None = None) -> Dict[str, str]:
    from mlflow.tracking import MlflowClient

    client = MlflowClient(tracking_uri=resolve_tracking_uri(paths))
    return {exp.name: exp.experiment_id for exp in client.search_experiments()}


def log_run_summary(
    run_name: str,
    *,
    params: Optional[Dict[str, Any]] = None,
    metrics: Optional[Dict[str, float]] = None,
    artifact_paths: Iterable[Path] = (),
    experiment_name: str = "optimile_pipeline",
    paths: OptiMilePaths | None = None,
) -> str:
    import mlflow

    configure_mlflow(paths=paths, experiment_name=experiment_name)
    with mlflow.start_run(run_name=run_name) as active_run:
        if params:
            mlflow.log_params({k: str(v) for k, v in params.items()})
        if metrics:
            for k, v in metrics.items():
                mlflow.log_metric(k, float(v))
        for art in artifact_paths:
            art_path = Path(art)
            if art_path.exists():
                if art_path.is_dir():
                    mlflow.log_artifacts(str(art_path))
                else:
                    mlflow.log_artifact(str(art_path))
        return active_run.info.run_id


if __name__ == "__main__":
    cfg = load_config()
    p = build_paths(create_missing_dirs=False)
    uri = resolve_tracking_uri(p)
    exps = list_experiments(p)
    print(f"PROJECT: {cfg.get('project_name', 'optimile')}")
    print(f"TRACKING_URI: {uri}")
    print(f"EXPERIMENTS ({len(exps)}): {exps}")