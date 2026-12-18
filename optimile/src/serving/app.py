from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field, model_validator

from src.inference import DEPOT_COORDS
from src.serving.predictor import (
    get_available_routes,
    get_e2e_report,
    inspect_serving_artifacts,
    predict_live_route,
    predict_route_by_id,
    warmup_models,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("optimile.api")


class StopInput(BaseModel):
    stop_id: str = Field(min_length=1, max_length=64)
    lat: float = Field(ge=-90.0, le=90.0)
    lng: float = Field(ge=-180.0, le=180.0)
    packages: float = Field(default=1.0, ge=0.0)
    volume_cm3: float = Field(default=1000.0, ge=0.0)
    max_pkg_volume_cm3: float = Field(default=1000.0, ge=0.0)
    zone_id: str = Field(default="", max_length=64)
    has_time_window: bool = False
    tw_start_h: float = Field(default=0.0, ge=-2.0, le=24.0)
    tw_end_h: float = Field(default=0.0, ge=-2.0, le=24.0)

    @model_validator(mode="after")
    def _validate_stop(self) -> "StopInput":
        if self.volume_cm3 > 0 and self.max_pkg_volume_cm3 > self.volume_cm3:
            raise ValueError("max_pkg_volume_cm3 cannot exceed volume_cm3.")
        if self.has_time_window and self.tw_end_h < self.tw_start_h:
            raise ValueError("tw_end_h must be >= tw_start_h when has_time_window=True.")
        return self


class RoutePredictionRequest(BaseModel):
    station: str
    route_id: str | None = None
    stops: list[StopInput] = Field(min_length=1, max_length=250)
    seed: int = 42


class RouteByIdRequest(BaseModel):
    route_id: str = Field(min_length=1)
    split: Literal["train", "val", "test"] = "test"
    seed: int = 42


@asynccontextmanager
async def lifespan(_: FastAPI):
    try:
        info = warmup_models()
        logger.info("Startup warmup: %s", info)
    except Exception as exc:  # keep /health alive to report exact fault
        logger.warning("Startup warmup failed: %s", exc)
    yield


app = FastAPI(
    title="OptiMile Route Optimization API",
    version="1.0.0",
    lifespan=lifespan,
)


@app.get("/health")
def health() -> dict[str, Any]:
    return inspect_serving_artifacts()


@app.get("/stations")
def stations() -> list[dict[str, Any]]:
    return [
        {"station_code": code, "depot_lat": coords[0], "depot_lng": coords[1]}
        for code, coords in sorted(DEPOT_COORDS.items())
    ]


@app.get("/routes")
def list_routes(
    split: Literal["train", "val", "test"] = "test",
    limit: int = Query(default=50, ge=1, le=500),
) -> list[dict[str, Any]]:
    try:
        return get_available_routes(split=split, limit=limit)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# Sync `def` so FastAPI dispatches CPU-bound inference to its threadpool
@app.post("/predict/route")
def predict_route(payload: RoutePredictionRequest) -> dict[str, Any]:
    try:
        result = predict_live_route(
            station=payload.station,
            stops=[s.model_dump() for s in payload.stops],
            route_id=payload.route_id,
            seed=payload.seed,
        )
        return result.to_dict()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/predict/by-id")
def predict_by_id(payload: RouteByIdRequest) -> dict[str, Any]:
    try:
        result = predict_route_by_id(
            route_id=payload.route_id,
            split=payload.split,
            seed=payload.seed,
        )
        return result.to_dict()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/metrics/e2e")
def metrics_e2e() -> dict[str, Any]:
    try:
        return get_e2e_report()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc