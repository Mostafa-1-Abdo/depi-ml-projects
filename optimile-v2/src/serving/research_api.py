"""Experimental local-only external-matrix API; separate from V1 serving."""
from __future__ import annotations

from typing import Any, Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from src.localization.schema import RouteManifest, TravelMatrix
from src.routing.benchmark import benchmark_route
from src.routing.schedule import evaluate_schedule

app = FastAPI(
    title="OptiMile V2 — Matrix Research API",
    description="Experimental static open-route research interface. No trained models or external network calls.",
    version="0.1.0",
)

ClassicalMethod = Literal["input_order", "nearest_neighbor", "nn_local_search", "exact"]


class BenchmarkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    manifest: dict[str, Any]
    matrix: dict[str, Any]
    reference_matrix: dict[str, Any] | None = None
    methods: list[ClassicalMethod] = Field(
        default_factory=lambda: ["input_order", "nearest_neighbor", "nn_local_search"],
        min_length=1, max_length=4,
    )


@app.get("/health")
def health() -> dict[str, Any]:
    return {"ready": True, "scope": "research_classical_only", "trained_models_loaded": False}


@app.post("/benchmark")
def benchmark(payload: BenchmarkRequest) -> dict[str, Any]:
    try:
        manifest = RouteManifest.from_dict(payload.manifest)
        matrix = TravelMatrix.from_dict(payload.matrix)
        reference = TravelMatrix.from_dict(payload.reference_matrix) if payload.reference_matrix is not None else None
        return benchmark_route(manifest, matrix, reference_matrix=reference, methods=payload.methods)
    except (ValueError, TypeError, KeyError, OverflowError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


class ScheduleRequest(BaseModel):
    """Only explicit matrices and fixed stop orders; no external network calls."""
    model_config = ConfigDict(extra="forbid")
    manifest: dict[str, Any]
    matrix: dict[str, Any]
    sequence: list[str] = Field(min_length=2, max_length=251)
    service_source: Literal["planned", "observed"] = "planned"
    assumed_service_seconds: float | None = Field(default=None, ge=0, allow_inf_nan=False, strict=True)


@app.post("/schedule")
def schedule(payload: ScheduleRequest) -> dict[str, Any]:
    try:
        manifest = RouteManifest.from_dict(payload.manifest)
        matrix = TravelMatrix.from_dict(payload.matrix)
        return evaluate_schedule(manifest, matrix, payload.sequence, service_source=payload.service_source,
                                 assumed_service_seconds=payload.assumed_service_seconds)
    except (ValueError, TypeError, KeyError, OverflowError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
