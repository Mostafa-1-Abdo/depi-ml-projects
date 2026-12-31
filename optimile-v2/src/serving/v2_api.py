"""Local V2 inference API with explicit trusted model directory; separate from V1."""

from __future__ import annotations
import os
import importlib.util
from pathlib import Path
from typing import Any
from fastapi import FastAPI, HTTPException, Request as HTTPRequest
from fastapi.responses import JSONResponse
from threading import Lock
from pydantic import BaseModel, ConfigDict
from src.localization.schema import RouteManifest, TravelMatrix
from src.simulation.predictor import predict_route

app = FastAPI(
    title="OptiMile V2 Simulation Pilot",
    description="Local simulation-trained models; not validated on real operations.",
    version="2.0.0-experimental",
)


def public_demo_mode():
    return os.environ.get("OPTIMILE_PUBLIC_DEMO", "").strip() == "1"


_DEMO_SLOT = Lock()


@app.middleware("http")
async def prevent_dispatch_cache(request: HTTPRequest, call_next):
    response = await call_next(request)
    path = request.url.path
    if (path.startswith("/api/v2/dynamic/") or path in
            {"/api/v2/plan", "/api/v2/custom-plan", "/api/v2/dispatch/custom-preview"}):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"
    return response


@app.middleware("http")
async def limit_public_demo(request: HTTPRequest, call_next):
    if not public_demo_mode() or request.method != "POST":
        return await call_next(request)
    if request.url.path == "/predict":
        return JSONResponse({"detail": "Raw model inference is disabled on the hosted demo."}, status_code=403)
    if not request.url.path.startswith("/api/v2/"):
        return await call_next(request)
    try:
        if int(request.headers.get("content-length", "0")) > 512 * 1024:
            return JSONResponse({"detail": "Demo request too large."}, status_code=413)
    except ValueError:
        return JSONResponse({"detail": "Invalid request size."}, status_code=400)
    if not _DEMO_SLOT.acquire(blocking=False):
        return JSONResponse({"detail": "Demo is processing another request. Please try again shortly."}, status_code=429)
    try:
        return await call_next(request)
    finally:
        _DEMO_SLOT.release()


def artifact_dir():
    return Path(
        os.environ.get(
            "OPTIMILE_V2_ARTIFACTS",
            Path(__file__).resolve().parents[2] / "workspace_v2" / "artifacts",
        )
    )


@app.get("/health")
def health():
    root = artifact_dir()
    required = [
        "tier1/best_model.joblib",
        "tier2/best_model.joblib",
        "tier3/best_strategy.json",
    ]
    missing = [p for p in required if not (root / p).is_file()]
    ppo_ready = importlib.util.find_spec("torch") is not None and (
        (root / "tier3" / "ppo_candidate" / "tier3_ppo_policy.pt").is_file()
        or (root / "tier3" / "tier3_ppo_policy.pt").is_file()
    )
    return {
        "ready": not missing,
        "missing": missing,
        "ppo_ready": ppo_ready,
        "scope": "simulation-trained pilot; presence check, not accuracy verification",
    }


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")
    manifest: dict[str, Any]
    road_matrix: dict[str, Any]
    vehicles: list[dict[str, Any]] | None = None
    enforce_windows: bool = False
    strategy_override: str | None = None


@app.post("/predict")
def predict(payload: Request):
    if not health()["ready"]:
        raise HTTPException(
            status_code=503,
            detail="V2 trained artifacts are missing from the configured local workspace.",
        )
    try:
        route = RouteManifest.from_dict(payload.manifest)
        matrix = TravelMatrix.from_dict(payload.road_matrix)
        return predict_route(
            route,
            matrix,
            artifact_dir(),
            vehicles=payload.vehicles,
            enforce_windows=payload.enforce_windows,
            strategy_override=payload.strategy_override,
        )
    except (ValueError, TypeError, KeyError, RuntimeError, FileNotFoundError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# Local product-style front end: no external map/analytics services.
import json
import math
import csv
import io
from functools import lru_cache
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import Field
import numpy as np
from src.simulation.map_paths import route_lines, road_matrix_for_manifest, planning_road_costs
from src.routing.fleet import automatic_capacity
from src.localization.schema import Depot, Stop
from src.simulation.dynamic import dispatch_seed, start as start_state, prepared_initial_result
from src.serving.dynamic_api import register_dynamic_routes, PreparedDispatchStore
from src.simulation import traffic

LIVE_TRAFFIC_CACHE = traffic.LiveTrafficCache()
PREPARED_DISPATCHES = PreparedDispatchStore()

WEB = Path(__file__).with_name("v2_web")
ROOT = Path(__file__).resolve().parents[2]
COLORS = ["#3478f6", "#f39a36", "#15a06e", "#9867df", "#e35a86", "#9b9c28"]


def data_root():
    return Path(os.environ.get("OPTIMILE_V2_DATA", ROOT / "data_v2" / "raw"))


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def dataset_root():
    return data_root() / "egypt_sim_pilot"


@app.get("/ready")
def ready():
    required = [data_root() / "cairo_osm_road_graph_odbl.npz", dataset_root() / "metadata.json",
                dataset_root() / "road_reference_cases.json"]
    if not health()["ready"] or not all(path.is_file() for path in required):
        raise HTTPException(503, "Demo runtime assets not ready.")
    return {"ready": True}


def route_index():
    base = dataset_root()
    return {
        item["route_id"]
        if "route_id" in item
        else read_json(base / item["manifest"])["route_id"]: item
        for item in read_json(base / "road_reference_cases.json")
    }


def route_case(route_id):
    base = dataset_root()
    item = route_index().get(route_id)
    if item is None:
        raise HTTPException(404, "Unknown synthetic route.")
    m = RouteManifest.from_dict(read_json(base / item["manifest"]))
    b = TravelMatrix.from_dict(read_json(base / item["matrix"])).aligned(m.node_ids)
    ref = TravelMatrix.from_dict(read_json(base / item["reference_matrix"])).aligned(
        m.node_ids
    )
    if (
        m.source_kind != "simulation"
        or ref.source_kind != "simulation"
        or b.source_kind != "road_network_estimate"
    ):
        raise ValueError("Invalid synthetic route provenance.")
    return m, b, ref


@app.get("/api/v2/catalog")
def catalog():
    try:
        routes = []
        for route_id, item in route_index().items():
            m = RouteManifest.from_dict(read_json(dataset_root() / item["manifest"]))
            routes.append(
                {
                    "id": route_id,
                    "split": m.split,
                    "date": m.departure_date,
                    "departure": m.departure_time,
                    "stops": len(m.stops),
                    "volume_cm3": sum(s.volume_cm3 or 0 for s in m.stops),
                }
            )
        return {
            "metadata": read_json(dataset_root() / "metadata.json"),
            "routes": routes,
            "health": health(),
            "routing_bounds": {
                "south": 30.02,
                "west": 31.20,
                "north": 30.105,
                "east": 31.31,
            },
        }
    except FileNotFoundError as exc:
        raise HTTPException(
            503, "Extract the V2 local bundle into the repository root."
        ) from exc


@app.get("/api/v2/dispatch/catalog")
def dispatch_catalog():
    data = catalog()
    # Keep held-out demos first without exposing research split labels to the product.
    ranked = sorted(
        data["routes"],
        key=lambda route: {"test": 0, "val": 1, "train": 2}.get(route["split"], 3),
    )
    return {
        "routes": [
            {k: v for k, v in route.items() if k != "split"} for route in ranked
        ],
        "routing_bounds": data["routing_bounds"],
        "public_demo": public_demo_mode(),
        "health": {
            "ready": data["health"]["ready"],
            "missing": data["health"]["missing"],
        },
    }


@app.get("/api/v2/metrics")
def metrics():
    try:
        root = artifact_dir()
        report = {
            t: read_json(root / t / "benchmark.json")
            for t in ("tier1", "tier2", "tier3")
        }
        p = root.parent / "reports" / "speed_plausibility.json"
        if p.is_file():
            report["speed_plausibility"] = read_json(p)
        return report
    except FileNotFoundError as exc:
        raise HTTPException(503, "V2 experiment reports are missing.") from exc


class PlanOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    strategy_override: str | None = None
    enforce_windows: bool = False
    vehicle_count: int = Field(default=1, ge=1, le=6)
    capacity_cm3: float | None = Field(default=None, gt=0, le=100_000_000)
    vehicle_capacities_cm3: list[float] | None = Field(default=None, max_length=6)
    traffic_refresh: bool = False
    prior_sequences: dict[str, list[str]] | None = Field(default=None, max_length=6)


class PlanRequest(PlanOptions):
    route_id: str = Field(max_length=100)


@lru_cache(maxsize=2)
def _graph(path, mtime):
    with np.load(path, allow_pickle=False) as f:
        return {k: f[k] for k in ("coords", "rows", "cols", "base_seconds")}


def execute_plan(payload, manifest, base, reference=None):
    automatic = automatic_capacity(manifest, payload.vehicle_count)
    caps = payload.vehicle_capacities_cm3
    if caps is not None:
        if payload.capacity_cm3 is not None:
            raise ValueError("Choose uniform or individual capacity, not both.")
        if len(caps) != payload.vehicle_count or any(
            not math.isfinite(x) or x <= 0 or x > 100_000_000 for x in caps
        ):
            raise ValueError("Provide one finite positive capacity per vehicle.")
    else:
        caps = [payload.capacity_cm3 or automatic] * payload.vehicle_count
    use_fleet = (
        payload.vehicle_count > 1
        or payload.capacity_cm3 is not None
        or payload.vehicle_capacities_cm3 is not None
    )
    vehicles = (
        [
            {"vehicle_id": f"Vehicle {i + 1}", "capacity_cm3": caps[i]}
            for i in range(payload.vehicle_count)
        ]
        if use_fleet
        else None
    )
    # The first optimization is traffic-aware; subsequent plans share the
    # same public-road snapshot until the server's ten-minute refresh window.
    graph_path = data_root() / "cairo_osm_road_graph_odbl.npz"
    road_graph = _graph(str(graph_path), graph_path.stat().st_mtime_ns) if graph_path.is_file() else None
    weighted_graph = road_graph
    traffic_summary = {"source": "static", "affected_edges": 0}
    traffic_control = LIVE_TRAFFIC_CACHE.status()
    traffic_delta = None
    blocked_arcs = None
    snapshot = None
    if road_graph is not None and traffic_control["available"]:
        try:
            snapshot, traffic_control = LIVE_TRAFFIC_CACHE.get(road_graph, force=payload.traffic_refresh)
        except traffic.TrafficCooldown as exc:
            raise HTTPException(429, str(exc)) from exc
        if snapshot:
            try:
                weighted_graph, traffic_summary = traffic.adjusted_graph(road_graph, snapshot)
                if traffic_summary["affected_edges"]:
                    _, traffic_delta, blocked_arcs = planning_road_costs(road_graph, weighted_graph, manifest)
                else:
                    traffic_delta = np.zeros_like(base.values)
                # Historical synthetic driver savings are not comparable to
                # a route optimized using a present-day traffic snapshot.
                reference = None
            except ValueError as exc:
                weighted_graph = road_graph
                traffic_summary = {"source": "static", "affected_edges": 0}
                traffic_control = {**traffic_control, "error": str(exc)}
    elif road_graph is None:
        traffic_control = {**traffic_control, "auto_enabled": False}
    if blocked_arcs is not None and blocked_arcs.any() and vehicles is None:
        vehicles = [{"vehicle_id": "Vehicle 1", "capacity_cm3": caps[0]}]
    result = predict_route(
        manifest,
        base,
        artifact_dir(),
        vehicles=vehicles,
        enforce_windows=payload.enforce_windows,
        strategy_override=payload.strategy_override,
        traffic_delta=traffic_delta,
        prior_sequences=payload.prior_sequences,
        blocked_arcs=blocked_arcs,
    )
    p = result["plan"]
    sequences = []
    if p["status"] == "feasible":
        if vehicles:
            sequences = [
                (r["vehicle_id"], r["sequence"], COLORS[i])
                for i, r in enumerate(p["vehicle_routes"])
                if r["used"]
            ]
        else:
            sequences = [("Vehicle 1", p["sequence"], COLORS[0])]
    index = {key: i for i, key in enumerate(manifest.node_ids)}

    def recost(order):
        return sum(
            float(reference.values[index[a], index[b]])
            for a, b in zip(order, order[1:])
        )

    result["simulated_reference_drive_seconds"] = (
        sum(recost(s) for _, s, _ in sequences)
        if sequences and reference is not None
        else None
    )
    result["synthetic_driver_drive_seconds"] = (
        recost(manifest.driver_order)
        if sequences
        and payload.vehicle_count == 1
        and manifest.driver_order
        and reference is not None
        else None
    )
    result["routes"] = [
        {"vehicle": label, "sequence": order, "color": color}
        for label, order, color in sequences
    ]
    assignment = {
        node: {"vehicle": label, "order": i, "color": color}
        for label, seq, color in sequences
        for i, node in enumerate(seq[1:], 1)
    }
    result["stops"] = [
        {
            "id": manifest.depot.node_id,
            "lat": manifest.depot.lat,
            "lng": manifest.depot.lng,
            "depot": True,
        },
        *[
            {
                "id": s.stop_id,
                "lat": s.lat,
                "lng": s.lng,
                "packages": s.packages,
                "volume_cm3": s.volume_cm3,
                "has_time_window": s.has_time_window,
                "tw_start_h": s.tw_start_h,
                "tw_end_h": s.tw_end_h,
                "service_seconds": result["predicted_service_seconds"][s.stop_id],
                **assignment.get(s.stop_id, {}),
            }
            for s in manifest.stops
        ],
    ]
    if weighted_graph is not None:
        # The bundled wide basemap provides background cartography; avoid
        # repeatedly transferring tens of thousands of redundant road segments.
        labelled = (data_root() / "cairo_basemap.json.gz").is_file()
        include_baseline = bool(
            manifest.driver_order
            and payload.vehicle_count == 1
            and reference is not None
        )
        geometry_sequences = sequences + (
            [("Simulated driver", manifest.driver_order, "#8b9db6")]
            if include_baseline
            else []
        )
        result["map"] = route_lines(
            weighted_graph,
            manifest,
            geometry_sequences,
            max_background_edges=5000 if labelled else 16000,
        )
        result["map"]["scope"] = (
            "OSM road geometry with sampled TomTom traffic; no live navigation."
            if traffic_summary["source"] == "tomtom" else "Static OSM road geometry; no live navigation."
        )
        if include_baseline:
            result["map"]["baseline"] = next(
                (
                    path
                    for path in result["map"]["paths"]
                    if path["vehicle"] == "Simulated driver"
                ),
                None,
            )
            result["map"]["paths"] = [
                path
                for path in result["map"]["paths"]
                if path["vehicle"] != "Simulated driver"
            ]
    else:
        result["map"] = None
    result["input_kind"] = manifest.source_kind
    result["departure_date"] = manifest.departure_date
    result["departure_time"] = manifest.departure_time
    result["departure_timezone"] = manifest.departure_timezone
    if traffic_delta is not None:
        traffic_summary["traffic_delay_seconds"] = sum(
            float(traffic_delta[index[a], index[b]])
            for _, order, _ in sequences for a, b in zip(order, order[1:])
        )
    result["traffic"] = traffic_summary
    result["traffic_control"] = traffic_control
    if sequences and len(manifest.stops) <= 100 and graph_path.is_file():
        result["dynamic_seed"] = dispatch_seed(manifest, caps, sequences, payload.enforce_windows)
        seed = result["dynamic_seed"]
        seed["live_enabled"] = traffic_control["auto_enabled"]
        # Only reuse server-generated, fully scheduled routes. A changed or
        # unavailable traffic snapshot causes Start dispatch to replan normally.
        try:
            state = start_state(seed)
            state["traffic"] = snapshot if traffic_summary["source"] == "tomtom" else {"source": "static"}
            prepared_id = PREPARED_DISPATCHES.remember(
                seed, state["traffic"], prepared_initial_result(state, result, traffic_delta))
            if prepared_id:
                seed["prepared_id"] = prepared_id
        except (ValueError, KeyError, TypeError):
            # Planning may still be useful even when a dispatch seed cannot be
            # prepared (e.g. missing schedule or incompatible local dataset).
            pass
    result.pop("predicted_matrix", None)
    return result


_RESEARCH_FIELDS = {
    "tier1_model",
    "tier2_model",
    "tier3_method",
    "predicted_service_seconds",
    "matrix_source_name",
    "matrix_source_kind",
}


def public_dispatch(value):
    if isinstance(value, dict):
        return {
            k: public_dispatch(v) for k, v in value.items() if k not in _RESEARCH_FIELDS
        }
    if isinstance(value, list):
        return [public_dispatch(x) for x in value]
    return value


@app.post("/api/v2/plan")
def plan(payload: PlanRequest):
    if not health()["ready"]:
        raise HTTPException(503, "Trained V2 artifacts are missing.")
    try:
        manifest, base, reference = route_case(payload.route_id)
        return public_dispatch(execute_plan(payload, manifest, base, reference))
    except (ValueError, TypeError, KeyError, RuntimeError, FileNotFoundError) as exc:
        raise HTTPException(422, str(exc)) from exc


class CustomPlanRequest(PlanOptions):
    stops_csv: str = Field(min_length=10, max_length=100000)
    depot_lat: float = Field(ge=-90, le=90)
    depot_lng: float = Field(ge=-180, le=180)
    departure_date: str = Field(max_length=10)
    departure_time: str = Field(max_length=8)


CSV_FIELDS = (
    "stop_id",
    "lat",
    "lng",
    "packages",
    "volume_cm3",
    "max_pkg_volume_cm3",
    "tw_start_h",
    "tw_end_h",
)


def custom_manifest(payload, *, preview=False):
    rows = csv.DictReader(io.StringIO(payload.stops_csv.lstrip("\ufeff")))
    if not rows.fieldnames or not set(CSV_FIELDS[:6]).issubset(rows.fieldnames):
        raise ValueError("CSV requires: " + ", ".join(CSV_FIELDS[:6]))
    if len(rows.fieldnames) != len(set(rows.fieldnames)) or set(rows.fieldnames) - set(
        CSV_FIELDS
    ):
        raise ValueError(
            "Unexpected or duplicate CSV columns; use the supplied template."
        )
    graph_path = data_root() / "cairo_osm_road_graph_odbl.npz"
    graph = _graph(str(graph_path), graph_path.stat().st_mtime_ns)
    low = graph["coords"].min(0)
    stops = []
    for i, row in enumerate(rows, 1):
        if i > 100:
            raise ValueError("Local custom planning supports at most 100 stops.")
        if None in row:
            raise ValueError(f"Unexpected extra value on CSV row {i + 1}.")
        try:
            lat, lng = float(row["lat"]), float(row["lng"])
            start = (row.get("tw_start_h") or "").strip()
            end = (row.get("tw_end_h") or "").strip()
            if bool(start) != bool(end):
                raise ValueError("Both time-window bounds are required.")
            zone = f"GRID_{int((lat - low[0]) / 0.01):02d}_{int((lng - low[1]) / 0.01):02d}"
            stops.append(
                Stop(
                    row["stop_id"],
                    lat,
                    lng,
                    float(row["packages"]),
                    float(row["volume_cm3"]),
                    float(row["max_pkg_volume_cm3"]),
                    zone,
                    bool(start),
                    float(start) if start else None,
                    float(end) if end else None,
                )
            )
        except (ValueError, TypeError, OverflowError) as exc:
            raise ValueError(f"CSV row {i + 1}: {exc}") from exc
    manifest = RouteManifest(
        "CUSTOM_LOCAL",
        Depot("CUSTOM", payload.depot_lat, payload.depot_lng, "Cairo", "DEPOT"),
        tuple(stops),
        "other",
        "User-supplied local scenario; no outcome labels",
        departure_date=payload.departure_date,
        departure_time=payload.departure_time,
        departure_timezone="Africa/Cairo",
    )
    if preview:
        return manifest
    base = road_matrix_for_manifest(graph, manifest)
    return manifest, base


def dispatch_preview(manifest):
    """Return only input points; no model inference or route optimization."""
    graph_path = data_root() / "cairo_osm_road_graph_odbl.npz"
    geometry = None
    if graph_path.is_file():
        labelled = (data_root() / "cairo_basemap.json.gz").is_file()
        geometry = route_lines(
            _graph(str(graph_path), graph_path.stat().st_mtime_ns),
            manifest,
            [],
            max_background_edges=1000 if labelled else 16000,
        )
    return {
        "route_id": manifest.route_id,
        "input_kind": manifest.source_kind,
        "status": "preview",
        "departure_date": manifest.departure_date,
        "departure_time": manifest.departure_time,
        "stops": [
            {
                "id": manifest.depot.node_id,
                "lat": manifest.depot.lat,
                "lng": manifest.depot.lng,
                "depot": True,
            },
            *[
                {
                    "id": s.stop_id,
                    "lat": s.lat,
                    "lng": s.lng,
                    "packages": s.packages,
                    "volume_cm3": s.volume_cm3,
                    "has_time_window": s.has_time_window,
                    "tw_start_h": s.tw_start_h,
                    "tw_end_h": s.tw_end_h,
                }
                for s in manifest.stops
            ],
        ],
        "routes": [],
        "map": geometry,
    }


@app.get("/api/v2/dispatch/preview/{route_id}")
def preview_route(route_id: str):
    try:
        item = route_index().get(route_id)
        if item is None:
            raise HTTPException(404, "Unknown demo dispatch.")
        manifest = RouteManifest.from_dict(read_json(dataset_root() / item["manifest"]))
        if manifest.source_kind != "simulation":
            raise ValueError("Invalid demo dispatch provenance.")
        return dispatch_preview(manifest)
    except (ValueError, TypeError, KeyError, RuntimeError, FileNotFoundError) as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/v2/dispatch/custom-preview")
def preview_custom(payload: CustomPlanRequest):
    try:
        return dispatch_preview(custom_manifest(payload, preview=True))
    except (ValueError, TypeError, KeyError, RuntimeError, FileNotFoundError) as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/v2/custom-plan")
def custom_plan(payload: CustomPlanRequest):
    if not health()["ready"]:
        raise HTTPException(503, "Trained V2 artifacts are missing.")
    try:
        manifest, base = custom_manifest(payload)
        return public_dispatch(execute_plan(payload, manifest, base))
    except (ValueError, TypeError, KeyError, RuntimeError, FileNotFoundError) as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get("/api/v2/template")
def csv_template():
    try:
        sample = next(iter(route_index()))
        manifest, _, _ = route_case(sample)
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for stop in manifest.stops:
            writer.writerow({key: getattr(stop, key) for key in CSV_FIELDS})
        return Response(
            buf.getvalue(),
            media_type="text/csv",
            headers={
                "Content-Disposition": 'attachment; filename="optimile_cairo_sample_stops.csv"',
                "X-Depot-Lat": str(manifest.depot.lat),
                "X-Depot-Lng": str(manifest.depot.lng),
                "X-Departure-Date": manifest.departure_date,
                "X-Departure-Time": manifest.departure_time,
            },
        )
    except (FileNotFoundError, StopIteration) as exc:
        raise HTTPException(503, "Local sample dataset missing.") from exc


@app.get("/api/v2/basemap")
def offline_basemap():
    path = data_root() / "cairo_basemap.json.gz"
    if not path.is_file():
        raise HTTPException(404, "Optional offline named basemap is unavailable.")
    return FileResponse(
        path,
        media_type="application/json",
        headers={"Content-Encoding": "gzip", "Cache-Control": "public, max-age=86400"},
    )


@app.get("/brand/logo.gif")
def brand_logo():
    return FileResponse(ROOT / "assets" / "logo.gif", media_type="image/gif")


@app.get("/brand/logo-{theme}.png")
def static_brand_logo(theme: str):
    if theme not in {"light", "dark"}:
        raise HTTPException(404, "Unknown logo appearance.")
    return FileResponse(ROOT / "assets" / f"logo-{theme}.png", media_type="image/png")


@app.get("/brand/logo-{theme}.webp", include_in_schema=False)
def legacy_static_brand_logo(theme: str):
    return static_brand_logo(theme)


@app.get("/research")
def research_home():
    return FileResponse(WEB / "research.html")


@app.get("/sw.js", include_in_schema=False)
def service_worker():
    return FileResponse(WEB / "sw.js", media_type="application/javascript", headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})


@app.get("/")
def home():
    return FileResponse(WEB / "index.html")


app.mount("/static/v2", StaticFiles(directory=WEB, check_dir=False), name="v2-web")


register_dynamic_routes(app, artifact_dir, lambda: _graph(
    str(data_root() / "cairo_osm_road_graph_odbl.npz"),
    (data_root() / "cairo_osm_road_graph_odbl.npz").stat().st_mtime_ns,
), cache=LIVE_TRAFFIC_CACHE, prepared=PREPARED_DISPATCHES,
    checkpoint_key_path=lambda: (Path(os.environ["OPTIMILE_TRAFFIC_BUDGET_PATH"]).parent
        if os.environ.get("OPTIMILE_TRAFFIC_BUDGET_PATH") else artifact_dir().parent
    ) / ".dispatch-recovery.key")
