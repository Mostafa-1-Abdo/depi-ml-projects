"""Convert portable CSVs and Amazon route-level records into the V2 contract."""
from __future__ import annotations

import csv
import json
import math
from pathlib import Path
from typing import Any, Mapping

from .depots import load_depots
from .schema import Depot, RouteManifest, Stop, TravelMatrix, finite

_MISSING = {"", "nan", "none", "null", "nat"}
_SMALL_JSON_BYTES = 32 * 1024 * 1024


def _optional(value):
    if value is None or (isinstance(value, str) and value.strip().lower() in _MISSING):
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    return value


def _bool(value):
    value = _optional(value)
    if value is None or isinstance(value, bool):
        return value
    token = str(value).strip().lower()
    if token in {"true", "1", "yes"}:
        return True
    if token in {"false", "0", "no"}:
        return False
    raise ValueError(f"Invalid time-window flag: {value!r}")


def _single_value(values, name, override=None):
    present = {str(v).strip() for v in values if _optional(v) is not None}
    if override is not None:
        present.add(str(override).strip())
    if len(present) > 1:
        raise ValueError(f"Conflicting {name} values in one manifest: {sorted(present)}")
    return next(iter(present), None)


def load_manifest_csv(
    path: str | Path, *, source_kind: str, source_name: str,
    depots: Mapping[str, Depot] | None = None, depot_code: str | None = None,
    route_id: str | None = None, split: str = "unspecified",
    departure_timezone: str | None = None,
) -> RouteManifest:
    """Accept the V1 manifest layout plus optional labels and departure date.

    A zero/zero window is treated as missing bounds, not a valid deadline.
    Missing package features remain null, allowing matrix-only classical routing.
    """
    path = Path(path)
    depots = load_depots() if depots is None else depots
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        fields = reader.fieldnames or []
        if len(set(fields)) != len(fields) or not {"stop_id", "lat", "lng"} <= set(fields):
            raise ValueError("CSV needs unique columns including stop_id, lat and lng.")
        rows = []
        for row in reader:
            if None in row or any(row[key] is None for key in fields):
                raise ValueError(f"Malformed CSV row {reader.line_num}.")
            rows.append(row)
            if len(rows) > 250:
                raise ValueError("CSV exceeds the supported 250 delivery stops.")
    return manifest_from_rows(rows, source_kind=source_kind, source_name=source_name,
                              depots=depots, depot_code=depot_code, route_id=route_id or path.stem,
                              split=split, departure_timezone=departure_timezone)


def manifest_from_rows(rows, *, source_kind: str, source_name: str,
                       depots: Mapping[str, Depot], route_id: str,
                       depot_code: str | None = None, split: str = "unspecified",
                       departure_timezone: str | None = None) -> RouteManifest:
    """Validate one manifest's rows, shared by the single and bulk adapters."""
    if not rows:
        raise ValueError("CSV has no delivery stops.")
    station = _single_value([r.get("station_code") for r in rows], "station_code", depot_code)
    if station is None or station not in depots:
        raise ValueError(f"Depot {station!r} is not in the selected registry; supply an explicit registry/code.")
    departure = _single_value([r.get("departure_time") for r in rows], "departure_time")
    departure_date = _single_value([r.get("departure_date") for r in rows], "departure_date")
    tz = _single_value([r.get("departure_timezone") for r in rows], "departure_timezone", departure_timezone)

    stops = []
    for i, row in enumerate(rows, start=2):
        try:
            has_tw = _bool(row.get("has_time_window"))
            start = finite(_optional(row.get("tw_start_h")), "tw_start_h", optional=True)
            end = finite(_optional(row.get("tw_end_h")), "tw_end_h", optional=True)
            if start == 0 and end == 0:
                start = end = None
            stops.append(Stop(
                stop_id=row["stop_id"], lat=row["lat"], lng=row["lng"],
                packages=_optional(row.get("packages")),
                volume_cm3=_optional(row.get("volume_cm3")),
                max_pkg_volume_cm3=_optional(row.get("max_pkg_volume_cm3")),
                zone_id=_optional(row.get("zone_id")), has_time_window=has_tw,
                tw_start_h=start, tw_end_h=end,
                planned_service_seconds=_optional(row.get("planned_service_seconds")),
                observed_service_seconds=_optional(row.get("observed_service_seconds")),
            ))
        except (KeyError, ValueError) as exc:
            raise ValueError(f"CSV row {i}: {exc}") from exc
    return RouteManifest(
        route_id=route_id, depot=depots[station], stops=tuple(stops),
        source_kind=source_kind, source_name=source_name, split=split,
        departure_time=departure, departure_date=departure_date, departure_timezone=tz,
    )


def _volume(package: Mapping[str, Any]) -> float | None:
    dims = package.get("dimensions") or {}
    parts = [finite(_optional(dims.get(k)), k, minimum=0, optional=True)
             for k in ("depth_cm", "height_cm", "width_cm")]
    if any(x is None for x in parts):
        return None
    return math.prod(parts)


def adapt_amazon_route(
    route_id: str, route_data: Mapping[str, Any], package_data: Mapping[str, Any], *,
    source_name: str = "Amazon Last Mile Routing Research Challenge 2021",
    split: str = "unspecified", actual_sequence: Mapping[str, Any] | None = None,
) -> RouteManifest:
    """Adapt one route-record pair without mixing package labels with features."""
    nodes = route_data.get("stops")
    if not isinstance(nodes, Mapping) or not isinstance(package_data, Mapping):
        raise ValueError("Amazon route requires stops and package records.")
    stations = [(node_id, node) for node_id, node in nodes.items()
                if str(node.get("type", "")).lower() == "station"]
    if len(stations) != 1:
        raise ValueError("Amazon route must contain exactly one Station node.")
    depot_id, station = stations[0]
    depot = Depot(code=route_data.get("station_code"), node_id=depot_id,
                  lat=station.get("lat"), lng=station.get("lng"), region="US")
    if set(package_data) - set(nodes):
        raise ValueError("Package records contain unknown stop IDs.")
    stops = []
    for node_id, node in nodes.items():
        if node_id == depot_id:
            continue
        if str(node.get("type", "")).lower() != "dropoff":
            raise ValueError(f"Unsupported Amazon stop type at {node_id}.")
        pkgs = package_data.get(node_id)
        if pkgs is not None and not isinstance(pkgs, Mapping):
            raise ValueError(f"Invalid package records at {node_id}.")
        packages = None if pkgs is None else list(pkgs.values())
        volumes = None if packages is None else [_volume(p) for p in packages]
        labels = None if packages is None else [
            finite(_optional(p.get("planned_service_time_seconds")), "planned_service_time_seconds", minimum=0, optional=True)
            for p in packages
        ]
        def complete_sum(values):
            return sum(values) if values is not None and all(v is not None for v in values) else None
        volume = complete_sum(volumes)
        maximum = max(volumes, default=0) if volume is not None else None
        has_tw = None if packages is None else any(
            _optional((p.get("time_window") or {}).get(k)) is not None
            for p in packages for k in ("start_time_utc", "end_time_utc")
        )
        stops.append(Stop(
            stop_id=node_id, lat=node.get("lat"), lng=node.get("lng"),
            packages=None if packages is None else len(packages), volume_cm3=volume,
            max_pkg_volume_cm3=maximum, zone_id=_optional(node.get("zone_id")),
            has_time_window=has_tw, planned_service_seconds=complete_sum(labels),
            # Package-level windows may differ; do not invent a stop-level deadline.
        ))

    order = None
    if actual_sequence is not None:
        actual = actual_sequence.get("actual")
        if not isinstance(actual, Mapping) or set(actual) != set(nodes):
            raise ValueError("Amazon driver sequence must cover all route nodes.")
        indices = list(actual.values())
        if any(isinstance(x, bool) or not isinstance(x, int) for x in indices) or sorted(indices) != list(range(len(nodes))):
            raise ValueError("Amazon driver sequence must have unique consecutive indices.")
        order = tuple(sorted(actual, key=actual.get))
    return RouteManifest(
        route_id=route_id, depot=depot, stops=tuple(stops), source_kind="amazon",
        source_name=source_name, split=split, driver_order=order,
        departure_date=_optional(route_data.get("date_YYYY_MM_DD")),
        departure_time=_optional(route_data.get("departure_time_utc")),
        departure_timezone="UTC",
    )


def adapt_amazon_matrix(manifest: RouteManifest, travel_times: Mapping[str, Any],
                        *, source_name="Amazon challenge supplied travel-time matrix") -> TravelMatrix:
    ids = manifest.node_ids
    values = []
    for i in ids:
        row = travel_times.get(i)
        if not isinstance(row, Mapping):
            raise ValueError(f"Missing travel matrix origin {i}.")
        values.append([row.get(j, 0) if i == j else row.get(j) for j in ids])
    # Provided costs describe the benchmark; their presence is not proof of sensor observations.
    return TravelMatrix(ids, values, "provided", source_name)


def _stream_keyed_json(path: Path, route_id: str, chunk_size: int = 256 * 1024):
    """Incrementally decode one top-level object entry using the stdlib parser.

    This also handles Amazon's non-standard NaN missing-value tokens, which
    strict streaming parsers reject. Memory is bounded by the largest record.
    """
    decoder = json.JSONDecoder()
    with path.open(encoding="utf-8-sig") as handle:
        buffer = ""
        pos = 0
        eof = False

        def refill():
            nonlocal buffer, pos, eof
            chunk = handle.read(chunk_size)
            eof = not chunk
            buffer = buffer[pos:] + chunk
            pos = 0
            if len(buffer) > 64 * 1024 * 1024:
                raise ValueError("An individual Amazon JSON record exceeds 64 MiB.")

        def skip_space():
            nonlocal pos
            while True:
                while pos < len(buffer) and buffer[pos].isspace():
                    pos += 1
                if pos < len(buffer) or eof:
                    return
                refill()

        def expect(token):
            nonlocal pos
            skip_space()
            if pos >= len(buffer) or buffer[pos] != token:
                raise ValueError(f"Malformed keyed JSON: expected {token!r}.")
            pos += 1

        def decode():
            nonlocal pos
            skip_space()
            while True:
                try:
                    value, end = decoder.raw_decode(buffer, pos)
                except json.JSONDecodeError:
                    if eof:
                        raise ValueError("Malformed or incomplete keyed JSON.")
                    refill()
                    continue
                # Keys are strings and route records are objects, so successful
                # decoding cannot end midway through a numeric token.
                pos = end
                return value

        refill()
        expect("{")
        skip_space()
        if pos < len(buffer) and buffer[pos] == "}":
            raise KeyError(f"Route {route_id!r} not found in {path}.")
        while True:
            key = decode()
            if not isinstance(key, str):
                raise ValueError("Expected a route ID string.")
            expect(":")
            value = decode()
            if not isinstance(value, dict):
                raise ValueError("Expected a route-record object.")
            skip_space()
            if pos >= len(buffer) or buffer[pos] not in (",", "}"):
                raise ValueError("Malformed JSON record separator.")
            if key == route_id:
                return value
            if buffer[pos] == "}":
                break
            expect(",")
    raise KeyError(f"Route {route_id!r} not found in {path}.")


def read_json_route(path: str | Path, route_id: str):
    """Read one keyed Amazon JSON record with bounded record-level memory."""
    path = Path(path)
    if path.stat().st_size <= _SMALL_JSON_BYTES:
        with path.open(encoding="utf-8-sig") as handle:
            data = json.load(handle)
        if route_id in data:
            return data[route_id]
        raise KeyError(f"Route {route_id!r} not found in {path}.")
    return _stream_keyed_json(path, route_id)


def load_matrix_csv(path: str | Path, *, source_kind: str, source_name: str) -> TravelMatrix:
    """Read a square directed matrix CSV with column and row IDs.

    The first header cell is a label (e.g. node_id); remaining header cells
    identify columns. Rows may be in any order and are matched by ID.
    """
    with Path(path).open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.reader(handle)
        header = next(reader, None)
        if not header or len(header) < 3:
            raise ValueError("Matrix CSV requires an ID column and at least two cost columns.")
        ids = tuple(value.strip() for value in header[1:])
        by_id = {}
        for row in reader:
            if len(row) != len(header) or row[0].strip() in by_id:
                raise ValueError("Matrix CSV has a malformed row or duplicate row ID.")
            by_id[row[0].strip()] = row[1:]
            if len(by_id) > 251:
                raise ValueError("Matrix CSV exceeds the supported node count.")
    if len(set(ids)) != len(ids) or set(ids) != set(by_id):
        raise ValueError("Matrix CSV row IDs must match its distinct column IDs.")
    return TravelMatrix(ids, [by_id[node] for node in ids], source_kind, source_name)
