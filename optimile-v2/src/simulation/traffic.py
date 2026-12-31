"""Opt-in traffic snapshots for the bounded Cairo graph.

Local scenarios are explicitly simulated. Live mode samples public-road
coordinates only, never shipment coordinates or customer data. No background
polling, key in server environment only. Unmatched roads keep nominal weights.
"""
from __future__ import annotations

import math
import logging
import os
import json
import tempfile
from pathlib import Path
from datetime import datetime, timezone

import numpy as np

from .road_graph import CAIRO_BBOX

TOMTOM_URL = "https://api.tomtom.com/traffic/services/4/flowSegmentData/absolute/18/json"
SAMPLE_BUDGET = 8


def in_area(lat, lng):
    s, w, n, e = CAIRO_BBOX
    return math.isfinite(lat) and math.isfinite(lng) and s <= lat <= n and w <= lng <= e


def scale_for(graph):
    return np.array([111000., 111000. * np.cos(np.radians(np.asarray(graph["coords"])[:, 0].mean()))])


def scenario(lat, lng, radius_m, multiplier):
    if not in_area(lat, lng) or not 100 <= radius_m <= 1500 or not 1.0 < multiplier <= 5:
        raise ValueError("Choose a congestion area inside Cairo, 100–1500 m radius, and slowdown between 1 and 5.")
    return {"source": "simulated", "lat": lat, "lng": lng, "radius_m": radius_m,
            "multiplier": multiplier}


def public_samples(graph):
    """Fixed public-road sample nodes, spread across 2x4 cells.

    Prefer relatively fast, longer road edges, not a customer's locations.
    These are sparse probes, not a city-wide traffic feed.
    """
    coords = np.asarray(graph["coords"], dtype=float)
    rows, cols = graph["rows"], graph["cols"]
    mids = (coords[rows] + coords[cols]) / 2
    scale = scale_for(graph)
    length = np.linalg.norm((coords[cols] - coords[rows]) * scale, axis=1)
    speed = length / np.maximum(0.01, graph["base_seconds"])
    s, w, n, e = CAIRO_BBOX
    samples = []
    for i in range(2):
        for j in range(4):
            lo = np.array([s + i * (n - s) / 2, w + j * (e - w) / 4])
            hi = lo + [(n - s) / 2, (e - w) / 4]
            idx = np.flatnonzero(np.all((mids >= lo) & (mids < hi), axis=1) & (length >= 20))
            if len(idx):
                k = idx[np.argmax(speed[idx] * np.minimum(length[idx], 150))]
                samples.append(tuple(float(x) for x in mids[k]))
    return samples[:SAMPLE_BUDGET]


def fetch_tomtom(graph, *, client=None):
    """Explicit capped request; no automatic retry, credentials never returned.

    Raw replies are kept only for this transient calculation. This experimental
    adapter requires the operator to confirm applicable provider licence terms.
    """
    key = os.environ.get("OPTIMILE_TOMTOM_KEY", "").strip()
    if not key:
        raise ValueError("Live traffic requires OPTIMILE_TOMTOM_KEY on the local server.")
    try:
        import httpx
    except ImportError as exc:
        raise ValueError("Install requirements.txt to enable live traffic.") from exc
    # The provider requires a query-string key; avoid HTTPX's INFO URL logging.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    owns = client is None
    client = client or httpx.Client(timeout=5.0, follow_redirects=False)
    readings = []
    attempts = 0
    try:
        for lat, lng in public_samples(graph):
            attempts += 1
            try:
                response = client.get(TOMTOM_URL, params={"key": key, "point": f"{lat:.6f},{lng:.6f}", "unit": "kmph"})
                if response.status_code in (401, 403, 429):
                    raise ValueError("Live traffic unavailable: check the API key or free usage limit.")
                if response.status_code != 200:
                    continue
                data = response.json()["flowSegmentData"]
                confidence = float(data["confidence"])
                current = float(data["currentSpeed"])
                free = float(data["freeFlowSpeed"])
                shape = np.asarray([[float(p["latitude"]), float(p["longitude"])]
                                    for p in data["coordinates"]["coordinate"]], dtype=float)
                if (not math.isfinite(confidence) or confidence < 0.5 or confidence > 1
                        or not math.isfinite(current) or not math.isfinite(free)
                        or free <= 0 or current < 0 or not 2 <= len(shape) <= 1000
                        or shape.shape != (len(shape), 2) or not np.isfinite(shape).all()):
                    continue
                # Require a sampled road geometry; never assume an entire city
                # shares a point measurement. Direction follows returned shape.
                closed = data.get("roadClosure") is True
                slowdown = 1.0 if current >= free else min(5.0, free / max(current, 1.0))
                readings.append({"shape": shape.tolist(), "confidence": confidence,
                                 "multiplier": slowdown, "closed": closed})
            except (httpx.HTTPError, KeyError, TypeError, OverflowError):
                # No exception text: HTTP errors may include a URL with the key.
                continue
            except ValueError as exc:
                if str(exc).startswith("Live traffic unavailable"):
                    raise
                continue
    finally:
        if owns:
            client.close()
    if not readings:
        raise ValueError("No usable live traffic samples were returned; previous snapshot unchanged.")
    return {"source": "tomtom", "sampled_at": datetime.now(timezone.utc).isoformat(),
            "attempted": attempts, "readings": readings}


def adjusted_graph(graph, snapshot):
    """Return fresh edge weights and coverage stats; never mutate base graph."""
    if not snapshot or snapshot["source"] == "static":
        return graph, {"source": "static", "affected_edges": 0}
    coords = np.asarray(graph["coords"], dtype=float)
    rows, cols = graph["rows"], graph["cols"]
    scale = scale_for(graph)
    start, end = coords[rows] * scale, coords[cols] * scale
    mids = (start + end) / 2
    factor = np.ones(len(rows), dtype=float)
    closed = np.zeros(len(rows), dtype=bool)
    matched = np.zeros(len(rows), dtype=bool)
    kind = snapshot["source"]
    if kind == "simulated":
        origin = np.array([snapshot["lat"], snapshot["lng"]]) * scale
        # Point-to-edge distance, including edges crossing the scenario area.
        v = end - start
        t = np.clip(np.sum((origin - start) * v, axis=1) / np.maximum(1e-9, np.sum(v * v, axis=1)), 0, 1)
        near = np.linalg.norm(start + t[:, None] * v - origin, axis=1) <= snapshot["radius_m"]
        factor[near] = snapshot["multiplier"]
        matched |= near
    elif kind == "tomtom":
        sampled_at = datetime.fromisoformat(snapshot["sampled_at"])
        if (datetime.now(timezone.utc) - sampled_at).total_seconds() > 900:
            raise ValueError("Live traffic snapshot is older than fifteen minutes. Refresh it or switch to static estimates before replanning.")
        v = end - start
        length = np.linalg.norm(v, axis=1)
        for reading in snapshot["readings"]:
            shape = np.asarray(reading["shape"], dtype=float) * scale
            candidate = np.flatnonzero(np.all((mids >= shape.min(0) - 30) & (mids <= shape.max(0) + 30), axis=1))
            if not len(candidate):
                continue
            pos, direction = mids[candidate], v[candidate]
            hit = np.zeros(len(candidate), dtype=bool)
            for a, b in zip(shape, shape[1:]):
                vec = b - a
                d = np.linalg.norm(vec)
                if d < 1:
                    continue
                projection = np.clip(((pos - a) @ vec) / d**2, 0, 1)
                dist = np.linalg.norm(pos - (a + projection[:, None] * vec), axis=1)
                alignment = (direction @ vec) / np.maximum(1e-9, length[candidate] * d)
                hit |= (dist <= 20) & (alignment >= 0.8)
            matches = candidate[hit]
            matched[matches] = True
            if reading["closed"]:
                closed[matches] = True
            else:
                factor[matches] = np.maximum(factor[matches], reading["multiplier"])
        if not matched.any():
            raise ValueError("Live samples did not reliably match Cairo road geometry; previous snapshot unchanged.")
    else:
        raise ValueError("Unknown traffic source.")
    keep = ~closed
    modified = {**graph, "rows": rows[keep], "cols": cols[keep],
                "base_seconds": np.asarray(graph["base_seconds"])[keep] * factor[keep]}
    summary = {"source": kind, "affected_edges": int(np.count_nonzero((factor > 1) | closed)),
               "matched_edges": int(np.count_nonzero(matched)), "closed_edges": int(closed.sum())}
    if kind == "simulated":
        summary.update({k: snapshot[k] for k in ("lat", "lng", "radius_m", "multiplier")})
    else:
        summary.update(sampled_at=snapshot["sampled_at"], attempted=snapshot["attempted"],
                       usable_samples=len(snapshot["readings"]))
    return modified, summary


class TrafficCooldown(ValueError):
    """Manual refresh is temporarily unavailable."""


class LiveTrafficCache:
    """Process-wide traffic snapshots, with a durable budget on public hosts.

    Hosted operation requires explicitly enabled live mode, a server-only key
    and a writable persistent ledger. We persist only counts/timestamps, not
    provider responses or API credentials. Local manual refresh remains intact.
    """

    def __init__(self, clock=None, wall_clock=None):
        from threading import RLock
        from time import monotonic, time
        self.clock = clock or monotonic
        self.wall_clock = wall_clock or time
        self.lock = RLock()
        self.last_attempt = -1e12
        self.last_success = -1e12
        self.snapshot = None
        self.error = None
        self.month = ""
        self.used = 0
        self.interval = 600
        self.cooldown = 60
        self.cap = 960

    def hosted(self):
        return os.environ.get("OPTIMILE_PUBLIC_DEMO", "").strip() == "1"

    def _ledger_path(self):
        raw = os.environ.get("OPTIMILE_TRAFFIC_BUDGET_PATH", "").strip()
        path = Path(raw) if raw else None
        if (path is None or not path.is_absolute() or not path.parent.is_dir()
                or not os.access(path.parent, os.W_OK)):
            return None
        return path

    def available(self):
        key = bool(os.environ.get("OPTIMILE_TOMTOM_KEY", "").strip())
        if not self.hosted():
            return key
        return (key and os.environ.get("OPTIMILE_PUBLIC_LIVE_TRAFFIC", "").strip() == "1"
                and self._ledger_path() is not None)

    def _month(self):
        month = datetime.now(timezone.utc).strftime("%Y-%m")
        if self.month != month:
            self.month, self.used = month, 0

    def _read_ledger(self):
        path = self._ledger_path()
        if path is None:
            raise ValueError("Hosted traffic requires persistent budget storage.")
        month = datetime.fromtimestamp(self.wall_clock(), timezone.utc).strftime("%Y-%m")
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {"month": month, "used": 0, "last_attempt": 0.0}
        if (not isinstance(data, dict) or type(data.get("used")) is not int or data["used"] < 0
                or not isinstance(data.get("month"), str)
                or not isinstance(data.get("last_attempt"), (int, float))
                or not math.isfinite(data["last_attempt"]) or data["last_attempt"] < 0):
            raise ValueError("Hosted traffic budget record is invalid.")
        if data["month"] != month:
            data = {**data, "month": month, "used": 0}
        return data

    def _write_ledger(self, data):
        path = self._ledger_path()
        if path is None:
            raise ValueError("Hosted traffic requires persistent budget storage.")
        temp = None
        try:
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as f:
                temp = Path(f.name)
                json.dump(data, f, separators=(",", ":"))
                f.flush()
                os.fsync(f.fileno())
            os.replace(temp, path)
        finally:
            if temp is not None and temp.exists():
                temp.unlink()

    def status(self):
        with self.lock:
            available = self.available()
            hosted = self.hosted()
            error = self.error
            exhausted = False
            next_refresh = manual = None
            if hosted:
                if available:
                    try:
                        data = self._read_ledger()
                        exhausted = data["used"] + SAMPLE_BUDGET > self.cap
                        if not exhausted:
                            next_refresh = max(0, math.ceil(data["last_attempt"] + self.interval - self.wall_clock()))
                    except (ValueError, OSError, TypeError):
                        exhausted = True
                        error = "Hosted traffic budget is unavailable; using static estimates."
                elif os.environ.get("OPTIMILE_PUBLIC_LIVE_TRAFFIC", "").strip() == "1":
                    error = "Hosted traffic requires a server key and persistent budget storage."
            else:
                self._month()
                now = self.clock()
                exhausted = self.used + SAMPLE_BUDGET > self.cap
                if available:
                    next_refresh = max(0, math.ceil(self.last_attempt + self.interval - now)) if not exhausted else None
                    manual = max(0, math.ceil(self.last_attempt + self.cooldown - now))
            return {
                "available": available, "auto_enabled": available and not exhausted,
                "next_refresh_seconds": next_refresh, "manual_refresh_seconds": manual,
                "manual_refresh_allowed": not hosted,
                "status_at": datetime.now(timezone.utc).isoformat(),
                "error": error, "quota_exhausted": exhausted,
            }

    def get(self, graph, *, force=False):
        with self.lock:
            if not self.available():
                return None, self.status()
            now = self.clock()
            if self.snapshot is not None and now - self.last_success > 900:
                self.snapshot = None
            if self.hosted():
                if force:
                    raise TrafficCooldown("The hosted demo refreshes automatically every ten minutes.")
                try:
                    data = self._read_ledger()
                    if data["used"] + SAMPLE_BUDGET > self.cap:
                        self.error = "Hosted free-pilot traffic request limit reached this month."
                        return self.snapshot, self.status()
                    if self.wall_clock() - data["last_attempt"] < self.interval:
                        if self.snapshot is None:
                            self.error = "Waiting for the next shared traffic refresh."
                        return self.snapshot, self.status()
                    # Reserve the maximum number of probes BEFORE any calls.
                    # A failed fetch or container restart cannot refund budget.
                    data["used"] += SAMPLE_BUDGET
                    data["last_attempt"] = self.wall_clock()
                    self._write_ledger(data)
                except (ValueError, OSError, TypeError):
                    self.error = "Hosted traffic budget is unavailable; using static estimates."
                    return None, self.status()
            else:
                self._month()
                if force and now - self.last_attempt < self.cooldown:
                    raise TrafficCooldown("Wait one minute before refreshing live traffic.")
                if not force and now - self.last_attempt < self.interval:
                    return self.snapshot, self.status()
                if self.used + SAMPLE_BUDGET > self.cap:
                    self.error = "Local free-pilot traffic request limit reached this month."
                    return self.snapshot, self.status()
                self.used += SAMPLE_BUDGET
            self.last_attempt = now
            try:
                self.snapshot = fetch_tomtom(graph)
                self.last_success = self.clock()
                self.error = None
            except (ValueError, RuntimeError, OSError) as exc:
                # Keep still-fresh successful data but never claim a failed
                # request yielded new observations. No hot-loop retries.
                self.error = str(exc)
            return self.snapshot, self.status()
