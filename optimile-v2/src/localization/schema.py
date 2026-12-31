"""Portable route and matrix contracts; no dependencies on trained models.

Coordinates are WGS84 degrees, times are seconds (except relative window hours),
and package volumes are cubic centimeters. Missing labels stay missing.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from datetime import date, time
from typing import Any, Mapping

import numpy as np

MAX_STOPS = 250
SCHEMA_VERSION = 1
ROUTE_SOURCES = {"amazon", "company", "simulation", "fixture", "other"}
MATRIX_SOURCES = {"observed", "provided", "model_prediction", "road_network_estimate", "simulation", "fixture"}
SPLITS = {"train", "val", "test", "evaluation", "unspecified"}


def identifier(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a nonempty string.")
    return value.strip()


def finite(value: Any, field: str, *, minimum: float | None = None,
           maximum: float | None = None, optional: bool = False) -> float | None:
    if value is None and optional:
        return None
    if isinstance(value, bool) or value is None:
        raise ValueError(f"{field} must be numeric.")
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{field} must be numeric.") from exc
    if not math.isfinite(result) or (minimum is not None and result < minimum) or (
        maximum is not None and result > maximum
    ):
        raise ValueError(f"{field} is outside its finite allowed range.")
    return result


def _from_mapping(cls, value):
    if not isinstance(value, Mapping):
        raise ValueError(f"{cls.__name__} must be an object.")
    try:
        return cls(**value)
    except TypeError as exc:
        raise ValueError(f"Invalid {cls.__name__} fields: {exc}") from exc


@dataclass(frozen=True, slots=True)
class Depot:
    code: str
    lat: float
    lng: float
    region: str
    node_id: str | None = None

    def __post_init__(self):
        object.__setattr__(self, "code", identifier(self.code, "depot.code"))
        object.__setattr__(self, "region", identifier(self.region, "depot.region"))
        object.__setattr__(self, "lat", finite(self.lat, "depot.lat", minimum=-90, maximum=90))
        object.__setattr__(self, "lng", finite(self.lng, "depot.lng", minimum=-180, maximum=180))
        object.__setattr__(self, "node_id", identifier(
            self.node_id if self.node_id is not None else f"DEPOT_{self.code}", "depot.node_id"))

    @classmethod
    def from_dict(cls, value):
        return _from_mapping(cls, value)


@dataclass(frozen=True, slots=True)
class Stop:
    stop_id: str
    lat: float
    lng: float
    packages: int | None = None
    volume_cm3: float | None = None
    max_pkg_volume_cm3: float | None = None
    zone_id: str | None = None
    has_time_window: bool | None = None
    tw_start_h: float | None = None
    tw_end_h: float | None = None
    planned_service_seconds: float | None = None
    observed_service_seconds: float | None = None

    def __post_init__(self):
        object.__setattr__(self, "stop_id", identifier(self.stop_id, "stop_id"))
        for key, lo, hi in (("lat", -90, 90), ("lng", -180, 180)):
            object.__setattr__(self, key, finite(getattr(self, key), key, minimum=lo, maximum=hi))
        packages = finite(self.packages, "packages", minimum=0, optional=True)
        if packages is not None and not packages.is_integer():
            raise ValueError("packages must be a whole number.")
        object.__setattr__(self, "packages", None if packages is None else int(packages))
        for key in ("volume_cm3", "max_pkg_volume_cm3", "planned_service_seconds", "observed_service_seconds"):
            object.__setattr__(self, key, finite(getattr(self, key), key, minimum=0, optional=True))
        if self.volume_cm3 is not None and self.max_pkg_volume_cm3 is not None and self.max_pkg_volume_cm3 > self.volume_cm3:
            raise ValueError("max_pkg_volume_cm3 must not exceed volume_cm3.")
        if self.packages == 0 and any(value not in (None, 0) for value in (self.volume_cm3, self.max_pkg_volume_cm3)):
            raise ValueError("Zero packages cannot have positive package volume.")
        if self.zone_id is not None:
            if not isinstance(self.zone_id, str):
                raise ValueError("zone_id must be a string or null.")
            object.__setattr__(self, "zone_id", self.zone_id.strip() or None)
        if self.has_time_window is not None and not isinstance(self.has_time_window, bool):
            raise ValueError("has_time_window must be boolean or null.")
        start = finite(self.tw_start_h, "tw_start_h", optional=True)
        end = finite(self.tw_end_h, "tw_end_h", optional=True)
        if (start is None) != (end is None):
            raise ValueError("Time-window boundaries must both be known or both null.")
        if start is not None and (self.has_time_window is not True or end <= start):
            raise ValueError("Known window bounds require has_time_window=true and start < end.")
        object.__setattr__(self, "tw_start_h", start)
        object.__setattr__(self, "tw_end_h", end)

    @classmethod
    def from_dict(cls, value):
        return _from_mapping(cls, value)


@dataclass(frozen=True, slots=True)
class RouteManifest:
    route_id: str
    depot: Depot
    stops: tuple[Stop, ...]
    source_kind: str
    source_name: str
    split: str = "unspecified"
    departure_date: str | None = None
    departure_time: str | None = None
    departure_timezone: str | None = None
    driver_order: tuple[str, ...] | None = None
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self):
        object.__setattr__(self, "route_id", identifier(self.route_id, "route_id"))
        object.__setattr__(self, "source_name", identifier(self.source_name, "source_name"))
        if self.schema_version != SCHEMA_VERSION or isinstance(self.schema_version, bool):
            raise ValueError(f"Unsupported manifest schema_version: {self.schema_version}")
        if self.source_kind not in ROUTE_SOURCES or self.split not in SPLITS:
            raise ValueError("Invalid manifest source_kind or split.")
        if not isinstance(self.depot, Depot):
            raise ValueError("depot must be a Depot.")
        stops = tuple(self.stops)
        if not 1 <= len(stops) <= MAX_STOPS or not all(isinstance(stop, Stop) for stop in stops):
            raise ValueError(f"A route requires 1–{MAX_STOPS} validated delivery stops.")
        object.__setattr__(self, "stops", stops)
        if len(set(self.node_ids)) != len(self.node_ids):
            raise ValueError("Depot and stop IDs must be unique within a route.")
        if self.departure_date is not None:
            if not isinstance(self.departure_date, str):
                raise ValueError("departure_date must be ISO YYYY-MM-DD.")
            date.fromisoformat(self.departure_date)
        if self.departure_time is not None:
            if not isinstance(self.departure_time, str):
                raise ValueError("departure_time must be an ISO clock time.")
            time.fromisoformat(self.departure_time)
        if self.departure_timezone is not None:
            object.__setattr__(self, "departure_timezone", identifier(self.departure_timezone, "departure_timezone"))
        if self.driver_order is not None:
            if isinstance(self.driver_order, str):
                raise ValueError("driver_order must be a sequence of node IDs.")
            order = tuple(self.driver_order)
            if any(not isinstance(x, str) for x in order) or len(order) != len(self.node_ids) or order[0] != self.depot.node_id or set(order) != set(self.node_ids):
                raise ValueError("Driver order must start at the depot and visit every node exactly once.")
            object.__setattr__(self, "driver_order", order)

    @property
    def node_ids(self) -> tuple[str, ...]:
        return (self.depot.node_id, *(stop.stop_id for stop in self.stops))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping):
            raise ValueError("Manifest must be an object.")
        payload = dict(value)
        if not isinstance(payload.get("stops"), (list, tuple)):
            raise ValueError("Manifest must contain a stops array.")
        payload["depot"] = Depot.from_dict(payload.get("depot"))
        payload["stops"] = tuple(Stop.from_dict(row) for row in payload["stops"])
        return _from_mapping(cls, payload)

    def policy_input(self, matrix: TravelMatrix) -> dict[str, Any]:
        """Construct the V1 PPO structural input; never include service labels.

        Missing package features cannot be guessed. Unknown windows are represented
        by the V1 zero-bound convention, not by claimed delivery deadlines.
        """
        for stop in self.stops:
            if any(value is None for value in (stop.packages, stop.volume_cm3, stop.max_pkg_volume_cm3)):
                raise ValueError(f"PPO requires package features; missing at stop {stop.stop_id}.")
        aligned = matrix.aligned(self.node_ids)
        return {
            "n": len(self.node_ids),
            "lat": np.array([self.depot.lat, *(s.lat for s in self.stops)], dtype=np.float32),
            "lng": np.array([self.depot.lng, *(s.lng for s in self.stops)], dtype=np.float32),
            "packages": np.array([0, *(s.packages for s in self.stops)], dtype=np.float32),
            "volume": np.array([0, *(s.volume_cm3 for s in self.stops)], dtype=np.float32),
            "maxvol": np.array([0, *(s.max_pkg_volume_cm3 for s in self.stops)], dtype=np.float32),
            "zone_raw": ["", *(s.zone_id or "" for s in self.stops)],
            "has_tw": np.array([0, *(int(s.has_time_window is True) for s in self.stops)], dtype=np.float32),
            "tw_start_h": np.array([0, *(s.tw_start_h if s.tw_start_h is not None else 0 for s in self.stops)], dtype=np.float32),
            "tw_end_h": np.array([0, *(s.tw_end_h if s.tw_end_h is not None else 0 for s in self.stops)], dtype=np.float32),
            "M": aligned.values.astype(np.float32),
        }


@dataclass(frozen=True, slots=True)
class TravelMatrix:
    node_ids: tuple[str, ...]
    values: np.ndarray
    source_kind: str
    source_name: str

    def __post_init__(self):
        if isinstance(self.node_ids, str):
            raise ValueError("Matrix node_ids must be an array.")
        ids = tuple(identifier(x, "matrix.node_id") for x in self.node_ids)
        if not 2 <= len(ids) <= MAX_STOPS + 1 or len(set(ids)) != len(ids):
            raise ValueError("Matrix node IDs must be unique and match a supported route size.")
        object.__setattr__(self, "node_ids", ids)
        if self.source_kind not in MATRIX_SOURCES:
            raise ValueError("Invalid matrix source_kind.")
        object.__setattr__(self, "source_name", identifier(self.source_name, "matrix.source_name"))
        try:
            values = np.array(self.values, dtype=np.float64, copy=True)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("Matrix values must be numeric.") from exc
        if values.shape != (len(ids), len(ids)):
            raise ValueError("Matrix dimensions must match its node IDs.")
        if not np.isfinite(values).all() or (values < 0).any() or (values > np.finfo(np.float32).max).any():
            raise ValueError("Matrix costs must be finite, non-negative and representable in float32; no missing edges.")
        if not np.all(values.diagonal() == 0):
            raise ValueError("Matrix diagonal must be zero (seconds).")
        values.setflags(write=False)
        object.__setattr__(self, "values", values)

    def aligned(self, node_ids) -> TravelMatrix:
        ids = tuple(node_ids)
        if len(ids) != len(self.node_ids) or set(ids) != set(self.node_ids):
            raise ValueError("Route and matrix node IDs differ.")
        if self.node_ids == ids:
            return self
        index = {node: i for i, node in enumerate(self.node_ids)}
        permutation = [index[node] for node in ids]
        return TravelMatrix(ids, self.values[np.ix_(permutation, permutation)], self.source_kind, self.source_name)

    def to_dict(self):
        return {"schema_version": SCHEMA_VERSION, "node_ids": list(self.node_ids),
                "travel_times_seconds": self.values.tolist(), "source_kind": self.source_kind,
                "source_name": self.source_name}

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping):
            raise ValueError("Matrix must be an object.")
        payload = dict(value)
        if payload.pop("schema_version", None) != SCHEMA_VERSION:
            raise ValueError("Matrix requires schema_version=1.")
        if "travel_times_seconds" not in payload:
            raise ValueError("Matrix requires travel_times_seconds.")
        payload["values"] = payload.pop("travel_times_seconds")
        return _from_mapping(cls, payload)
