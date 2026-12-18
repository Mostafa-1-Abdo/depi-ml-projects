"""Tier 1 LightGBM inference for directed stop-to-stop travel-time matrices."""
from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

import joblib
import numpy as np
import pandas as pd

from .feature_engineering import clean_zone_str

DEPOT_COORDS: dict[str, tuple[float, float]] = {
    "DAU1": (30.445236, -97.709418), "DBO1": (42.394375, -71.055555),
    "DBO2": (42.233353, -71.141617), "DBO3": (42.139891, -71.494346),
    "DCH1": (41.840375, -87.683736), "DCH2": (42.031368, -87.776596),
    "DCH3": (41.803295, -88.097259), "DCH4": (42.254346, -87.985697),
    "DLA3": (34.007369, -118.143927), "DLA4": (34.234850, -118.584210),
    "DLA5": (33.937865, -117.297380), "DLA7": (33.965477, -117.653303),
    "DLA8": (33.918699, -118.324843), "DLA9": (33.688122, -117.847178),
    "DSE2": (47.542170, -122.328049), "DSE4": (47.937344, -122.244952),
    "DSE5": (47.464945, -122.231073),
}


@lru_cache(maxsize=4)
def _load_tier1_cached(root_str: str) -> tuple[Any, dict[str, Any]]:
    root = Path(root_str)
    model_path = root / "tier1_best_tree_model.joblib"
    tables_path = root / "place_history_tables.npz"
    missing = [str(p) for p in (model_path, tables_path) if not p.is_file()]
    if missing:
        raise FileNotFoundError("Missing Tier 1 artifact(s): " + ", ".join(missing))

    model = joblib.load(model_path)
    with np.load(tables_path, allow_pickle=False) as data:
        tables: dict[str, Any] = {"g0": float(data["g0"])}
        for name in ("from_area", "to_area", "area_pair"):
            keys = data[f"{name}_keys"].copy()
            sums = data[f"{name}_sum"].copy()
            counts = data[f"{name}_count"].copy()
            if not (len(keys) == len(sums) == len(counts)):
                raise ValueError(f"Corrupt Tier 1 history table: {name} lengths differ")
            if len(keys) and np.any(keys[1:] < keys[:-1]):
                raise ValueError(f"Tier 1 history keys are not sorted: {name}")
            keys.setflags(write=False)
            sums.setflags(write=False)
            counts.setflags(write=False)
            tables[name] = (keys, sums, counts)
    return model, tables


def load_tier1_artifacts(artifacts_dir: str | Path) -> tuple[Any, dict[str, Any]]:
    return _load_tier1_cached(str(Path(artifacts_dir).resolve()))


def _extract_zone_parts(zone_values: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    zone_series = pd.Series(zone_values, dtype="object").fillna("UNK")
    cat_s = zone_series.astype("category")
    parsed = pd.Series(cat_s.cat.categories.astype(str)).str.extract(r"^([A-Z]+)-(\d+)\.(\d+)")
    macro = np.append(parsed[0].fillna("").to_numpy(dtype=object), "")
    area = np.append(pd.to_numeric(parsed[1]).fillna(-1).to_numpy(dtype="float32"), -1.0)
    sub = np.append(pd.to_numeric(parsed[2]).fillna(-1).to_numpy(dtype="float32"), -1.0)
    codes = cat_s.cat.codes.to_numpy()
    return macro[codes], area[codes], sub[codes]


def _encode_cell(lat: np.ndarray, lng: np.ndarray, grid_deg: float) -> np.ndarray:
    return (
        np.round(lat / grid_deg).astype("int64") * 1_000_003
        + np.round(lng / grid_deg).astype("int64")
    )


def _history_features(
    keys: np.ndarray,
    table: tuple[np.ndarray, np.ndarray, np.ndarray],
    g0: float,
) -> tuple[np.ndarray, np.ndarray]:
    unique_keys, total_sum, total_count = table
    if len(unique_keys) == 0:
        return np.full(len(keys), g0, dtype="float32"), np.zeros(len(keys), dtype="float32")
    pos = np.minimum(np.searchsorted(unique_keys, keys), len(unique_keys) - 1)
    hit = unique_keys[pos] == keys
    sums = np.where(hit, total_sum[pos], 0.0)
    counts = np.where(hit, total_count[pos], 0.0)
    pace = ((sums + 20.0 * g0) / (counts + 20.0)).astype("float32")
    visits = np.log1p(counts).astype("float32")
    return pace, visits


def _model_feature_names(model: Any) -> list[str]:
    names = getattr(model, "feature_names_in_", None)
    if names is not None:
        return list(names)
    names = getattr(model, "feature_name_", None)
    if names:
        return list(names)
    raise ValueError("Tier 1 model does not expose feature names; refusing to guess order")


def predict_travel_time_matrix(
    route: Mapping[str, Any],
    model: Any,
    tables: Mapping[str, Any],
    chunk_size: int = 60_000,
) -> np.ndarray:
    n = int(route["n"])
    if n < 1:
        raise ValueError("Route must contain at least the depot node")
    if chunk_size < 1:
        raise ValueError("chunk_size must be >= 1")
    station = str(route["station"])
    if station not in DEPOT_COORDS:
        raise ValueError(f"Unknown station_code {station!r}; valid: {sorted(DEPOT_COORDS)}")

    lat = np.asarray(route["lat"], dtype="float64")
    lng = np.asarray(route["lng"], dtype="float64")
    zones_raw = route["zone_raw"]
    if len(lat) != n or len(lng) != n or len(zones_raw) != n:
        raise ValueError("Route n, lat, lng, and zone_raw lengths must match")
    if not (np.isfinite(lat).all() and np.isfinite(lng).all()):
        raise ValueError("Route coordinates contain NaN or infinite values")

    zones_arr = np.asarray([clean_zone_str(z) or "UNK" for z in zones_raw], dtype=object)
    zone_valid_node = zones_arr != "UNK"
    zcodes_map = {z: idx for idx, z in enumerate(pd.unique(zones_arr))}
    zcodes = np.asarray([zcodes_map[z] for z in zones_arr], dtype=np.int32)
    typ = np.where(np.arange(n) == 0, "Station", "Dropoff")

    ii, jj = np.where(~np.eye(n, dtype=bool))
    out = np.empty(len(ii), dtype=np.float32)
    depot_lat, depot_lng = DEPOT_COORDS[station]
    station_cats = sorted(DEPOT_COORDS)
    g0 = float(tables["g0"])
    feature_names = _model_feature_names(model)

    for start in range(0, len(ii), chunk_size):
        i_c = ii[start : start + chunk_size]
        j_c = jj[start : start + chunk_size]
        la1, lo1 = lat[i_c], lng[i_c]
        la2, lo2 = lat[j_c], lng[j_c]

        p1, p2 = np.radians(la1), np.radians(la2)
        hav_a = (
            np.sin((p2 - p1) / 2.0) ** 2
            + np.cos(p1) * np.cos(p2) * np.sin(np.radians(lo2 - lo1) / 2.0) ** 2
        )
        hav = (2.0 * 6371.0 * np.arcsin(np.sqrt(np.clip(hav_a, 0.0, 1.0)))).astype(np.float32)
        man = (
            np.abs(la2 - la1) * 111.195
            + np.abs(lo2 - lo1) * 111.195 * np.cos(np.radians((la1 + la2) / 2.0))
        ).astype(np.float32)
        dlat = (la2 - la1).astype(np.float32)
        dlng = (lo2 - lo1).astype(np.float32)
        m_len = len(i_c)

        from_type, to_type = typ[i_c], typ[j_c]
        from_zone, to_zone = zones_arr[i_c], zones_arr[j_c]
        same_zone = (
            zone_valid_node[i_c] & zone_valid_node[j_c] & (zcodes[i_c] == zcodes[j_c])
        ).astype(np.float32)

        X = pd.DataFrame(index=np.arange(m_len))
        X["station_code"] = pd.Categorical(np.full(m_len, station), categories=station_cats)
        X["from_is_station"] = (from_type == "Station").astype(np.float32)
        X["to_is_station"] = (to_type == "Station").astype(np.float32)
        X["is_station_leg"] = np.maximum(X["from_is_station"], X["to_is_station"])
        X["haversine_km"] = hav
        X["manhattan_km"] = man
        X["log_haversine"] = np.log1p(hav)
        X["detour_ratio"] = np.where(hav > 1e-6, man / np.maximum(hav, 1e-6), 1.0).astype(np.float32)
        dy = (dlat * 110.574).astype(np.float32)
        dx = (dlng * 111.32 * np.cos(np.radians((la1 + la2) / 2.0))).astype(np.float32)
        X["dx_km"] = dx
        X["dy_km"] = dy
        X["bearing_sin"] = np.sin(np.arctan2(dx, dy)).astype(np.float32)
        X["bearing_cos"] = np.cos(np.arctan2(dx, dy)).astype(np.float32)
        X["from_lat"] = la1.astype(np.float32)
        X["from_lng"] = lo1.astype(np.float32)
        X["to_lat"] = la2.astype(np.float32)
        X["to_lng"] = lo2.astype(np.float32)

        for prefix, p_lat, p_lng in (("from", la1, lo1), ("to", la2, lo2)):
            p_lat32 = p_lat.astype(np.float32)
            p_lng32 = p_lng.astype(np.float32)
            x_km = ((p_lng32 - depot_lng) * 111.32 * math.cos(math.radians(depot_lat))).astype(np.float32)
            y_km = ((p_lat32 - depot_lat) * 110.574).astype(np.float32)
            X[f"{prefix}_x_km"] = x_km
            X[f"{prefix}_y_km"] = y_km
            X[f"{prefix}_depot_km"] = np.hypot(x_km, y_km).astype(np.float32)

        fm, fa, fs = _extract_zone_parts(from_zone)
        tm, ta, ts = _extract_zone_parts(to_zone)
        valid_zones = (fm != "") & (tm != "")
        X["is_same_zone"] = same_zone
        X["same_macro_zone"] = (valid_zones & (fm == tm)).astype(np.float32)
        X["same_area"] = (valid_zones & (fm == tm) & (fa >= 0) & (ta >= 0) & (fa == ta)).astype(np.float32)
        X["same_subzone"] = (
            valid_zones & (fm == tm) & (fa == ta) & (fs >= 0) & (ts >= 0) & (fs == ts)
        ).astype(np.float32)
        X["area_gap"] = np.where(
            valid_zones & (fm == tm) & (fa >= 0) & (ta >= 0), np.abs(fa - ta), -1.0
        ).astype(np.float32)

        keys = (
            _encode_cell(la1, lo1, 0.005),
            _encode_cell(la2, lo2, 0.005),
            _encode_cell(la1, lo1, 0.010) * 1_000_000_007 + _encode_cell(la2, lo2, 0.010),
        )
        for name, key_values in zip(("from_area", "to_area", "area_pair"), keys):
            pace, visits = _history_features(key_values, tables[name], g0)
            X[f"pace_{name}"] = pace
            X[f"visits_{name}"] = visits

        missing_f = [name for name in feature_names if name not in X.columns]
        extra_f = [name for name in X.columns if name not in feature_names]
        if missing_f or extra_f:
            raise ValueError(f"Tier 1 feature schema mismatch. Missing={missing_f}; extra={extra_f}")

        prediction = np.asarray(model.predict(X[feature_names]), dtype=np.float32)
        if not np.isfinite(prediction).all():
            raise ValueError("Tier 1 model returned NaN or infinite predictions")
        out[start : start + len(i_c)] = np.clip(prediction, 0.0, None)

    matrix = np.zeros((n, n), dtype=np.float32)
    matrix[ii, jj] = out
    return matrix


def predict_matrix_from_artifacts(
    route: Mapping[str, Any],
    artifacts_dir: str | Path,
    chunk_size: int = 60_000,
) -> np.ndarray:
    model, tables = load_tier1_artifacts(artifacts_dir)
    return predict_travel_time_matrix(route, model, tables, chunk_size=chunk_size)