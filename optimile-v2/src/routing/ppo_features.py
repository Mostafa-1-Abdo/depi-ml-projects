from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

_ZONE_PAT = re.compile(r"^([A-Z]+)-(\d+)\.(\d+)")


def clean_zone_str(value: Any) -> str:
    """Normalize missing/sentinel zone values to empty string."""
    if value is None:
        return ""
    if isinstance(value, float) and math.isnan(value):
        return ""
    text = str(value).strip()
    return "" if text.upper() in ("", "NONE", "NAN", "UNK", "NULL") else text


def encode_zone_hierarchy(zone_list: Sequence[Any]) -> np.ndarray:
    """Local per-route (N, 3) int32 encoding used by the pointer policy.

    col 0 = subzone ('H-17.1A'), col 1 = area ('H-17'), col 2 = macro ('H').
    Index 0 (depot) and unknown zones are always -1 to avoid spurious matches.
    """
    n = len(zone_list)
    zc = np.full((n, 3), -1, dtype=np.int32)
    maps: list[dict[str, int]] = [{}, {}, {}]

    for i, raw in enumerate(zone_list):
        if i == 0:
            continue  # depot never shares a delivery zone
        s = clean_zone_str(raw)
        if not s:
            continue
        m = _ZONE_PAT.match(s)
        if m:
            macro = m.group(1)
            area = f"{m.group(1)}-{m.group(2)}"
            sub = s
        elif "-" in s:
            macro = s.split("-", 1)[0]
            area = s.split(".", 1)[0]
            sub = s
        else:
            macro = area = sub = s

        for lvl, token in enumerate((sub, area, macro)):
            if token not in maps[lvl]:
                maps[lvl][token] = len(maps[lvl])
            zc[i, lvl] = maps[lvl][token]
    return zc


def _as_float_array(route: Mapping[str, Any], key: str, n: int) -> np.ndarray:
    if key not in route:
        raise KeyError(f"Missing required route field: {key}")
    values = np.asarray(route[key], dtype=np.float64)
    if values.shape != (n,):
        raise ValueError(f"Route field '{key}' must have shape ({n},), got {values.shape}")
    if not np.isfinite(values).all():
        raise ValueError(f"Route field '{key}' contains non-finite values")
    return values


def build_node_features(route: Mapping[str, Any]) -> np.ndarray:
    """Reproduce Notebook 3 exact 12-dim node features (excludes service times)."""
    if "n" not in route:
        raise KeyError("Missing required route field: n")
    n = int(route["n"])
    if n < 2:
        raise ValueError(f"A route must contain at least 2 nodes, got {n}")

    lat = _as_float_array(route, "lat", n)
    lng = _as_float_array(route, "lng", n)
    packages = np.maximum(_as_float_array(route, "packages", n), 0.0)
    volume = np.maximum(_as_float_array(route, "volume", n), 0.0)
    maxvol = np.maximum(_as_float_array(route, "maxvol", n), 0.0)
    has_tw = _as_float_array(route, "has_tw", n)
    tw_start_h = _as_float_array(route, "tw_start_h", n)
    tw_end_h = _as_float_array(route, "tw_end_h", n)

    x_km = (lng - lng[0]) * 111.32 * math.cos(math.radians(float(lat[0])))
    y_km = (lat - lat[0]) * 110.574
    dist_depot_km = np.hypot(x_km, y_km)
    angle = np.arctan2(y_km, x_km)

    X = np.column_stack(
        [
            x_km / 10.0,
            y_km / 10.0,
            dist_depot_km / 10.0,
            np.sin(angle),
            np.cos(angle),
            np.log1p(packages),
            np.log1p(volume) / 12.0,
            np.log1p(maxvol) / 10.0,
            has_tw,
            tw_start_h / 8.0,
            tw_end_h / 8.0,
            np.zeros(n, dtype=np.float64),
        ]
    )
    X[0, 11] = 1.0  # depot flag
    if not np.isfinite(X).all():
        raise ValueError("Generated node features contain non-finite values")
    return X.astype(np.float32)


def build_zone_hierarchy(route: Mapping[str, Any]) -> np.ndarray:
    """Build (N, N, 3) pairwise zone hierarchy tensor from precomputed or raw zones."""
    n = int(route["n"])
    if "zc" in route and route["zc"] is not None:
        zc = np.asarray(route["zc"], dtype=np.int32)
    elif "zone_raw" in route:
        zc = encode_zone_hierarchy(route["zone_raw"])
    else:
        raise KeyError("Route must provide either 'zc' or 'zone_raw'.")

    if zc.shape != (n, 3):
        raise ValueError(f"Route field 'zc' must have shape ({n}, 3), got {zc.shape}")

    Z = np.zeros((n, n, 3), dtype=np.float32)
    for k in range(3):
        col = zc[:, k]
        Z[:, :, k] = ((col[:, None] == col[None, :]) & (col[:, None] >= 0)).astype(np.float32)
    return Z