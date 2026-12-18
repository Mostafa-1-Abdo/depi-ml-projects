from __future__ import annotations

import json
import logging
import pickle
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

import joblib
import numpy as np
import pandas as pd

from .feature_engineering import clean_zone_str
from .tier1_inference import DEPOT_COORDS

logger = logging.getLogger(__name__)


@lru_cache(maxsize=4)
def _load_tier2_cached(
    artifacts_dir_str: str,
) -> tuple[Any, list[str], dict[str, dict[str, int]], dict[str, Any]]:
    artifacts_dir = Path(artifacts_dir_str)
    model_path = artifacts_dir / "tier2_best_tree_model.joblib"
    cols_path = artifacts_dir / "tier2_feature_cols.json"
    cats_path = artifacts_dir / "tier2_cat_mappings.json"
    history_path = artifacts_dir / "tier2_place_history.pkl"

    for path in (model_path, cols_path, cats_path, history_path):
        if not path.is_file():
            raise FileNotFoundError(f"Missing Tier 2 artifact: {path}")

    model = joblib.load(model_path)
    feature_cols = json.loads(cols_path.read_text(encoding="utf-8"))
    cat_mappings = json.loads(cats_path.read_text(encoding="utf-8"))
    with history_path.open("rb") as f:
        history = pickle.load(f)

    logger.info("Loaded Tier 2 model: %s (%s)", model_path.name, type(model).__name__)
    return model, feature_cols, cat_mappings, history


def load_tier2_artifacts(
    artifacts_dir: str | Path,
) -> tuple[Any, list[str], dict[str, dict[str, int]], dict[str, Any]]:
    return _load_tier2_cached(str(Path(artifacts_dir).resolve()))


def _encode_loc_key(lat: np.ndarray, lng: np.ndarray, decimals: int) -> np.ndarray:
    scale = 10**decimals
    lat_key = pd.Series(lat).round(decimals).mul(scale).astype("int64").to_numpy()
    lng_key = pd.Series(lng).round(decimals).mul(scale).astype("int64").to_numpy()
    return lat_key * 10_000_000 + lng_key


def _build_structural_features(route: Mapping[str, Any]) -> pd.DataFrame:
    station = str(route["station"])
    if station not in DEPOT_COORDS:
        raise ValueError(f"Unknown station code: {station}")

    lat = np.asarray(route["lat"], dtype=np.float32)[1:]
    lng = np.asarray(route["lng"], dtype=np.float32)[1:]
    packages = np.asarray(route["packages"], dtype=np.float32)[1:]
    volume = np.asarray(route["volume"], dtype=np.float32)[1:]
    maxvol = np.asarray(route["maxvol"], dtype=np.float32)[1:]
    zone_raw = np.asarray([clean_zone_str(z) for z in route["zone_raw"][1:]], dtype=str)

    n = len(lat)
    if not all(len(x) == n for x in (lng, packages, volume, maxvol, zone_raw)):
        raise ValueError("Tier 2 route input arrays have inconsistent lengths.")

    X = pd.DataFrame(index=np.arange(n))
    X["station_code"] = station
    X["package_count"] = packages
    X["total_volume_cm3"] = volume
    X["max_package_volume_cm3"] = maxvol
    X["log_packages"] = np.log1p(packages)
    X["log_total_vol"] = np.log1p(volume)
    X["log_max_vol"] = np.log1p(maxvol)
    X["log_vol_per_pkg"] = np.log1p(volume / np.maximum(packages, 1.0))
    X["max_share"] = maxvol / np.maximum(volume, 1.0)

    lat0, lng0 = DEPOT_COORDS[station]
    X["lat"] = lat
    X["lng"] = lng
    X["x_km"] = ((lng - np.float32(lng0)) * 111.32 * np.cos(np.radians(np.float32(lat0)))).astype(np.float32)
    X["y_km"] = ((lat - np.float32(lat0)) * 110.574).astype(np.float32)
    X["depot_km"] = np.hypot(X["x_km"].to_numpy(), X["y_km"].to_numpy()).astype(np.float32)

    parsed = pd.Series(zone_raw).str.extract(r"^([A-Z]+)-(\d+)\.(\d+)")
    macro = parsed[0].fillna("?").to_numpy()
    area = parsed[1].fillna("?").to_numpy()
    X["area_num"] = pd.to_numeric(parsed[1], errors="coerce").fillna(-1).to_numpy(dtype=np.float32)
    X["sub_num"] = pd.to_numeric(parsed[2], errors="coerce").fillna(-1).to_numpy(dtype=np.float32)
    X["macro_num"] = np.asarray(
        [ord(v[0]) if isinstance(v, str) and v != "?" else 0 for v in macro],
        dtype=np.float32,
    )

    sc = np.repeat(station, n)
    X["macro_key"] = np.char.add(np.char.add(sc, "|"), macro.astype(str))
    X["area_key"] = np.char.add(np.char.add(X["macro_key"].to_numpy().astype(str), "-"), area.astype(str))
    X["zone_key"] = np.char.add(np.char.add(sc, "|"), zone_raw)
    return X


def _add_history_features(X: pd.DataFrame, history: dict[str, Any]) -> pd.DataFrame:
    lat = X["lat"].to_numpy()
    lng = X["lng"].to_numpy()
    keys = {
        "loc": _encode_loc_key(lat, lng, 6),
        "cell11m": _encode_loc_key(lat, lng, 4),
        "cell110m": _encode_loc_key(lat, lng, 3),
        "zone": X["zone_key"].to_numpy(),
    }
    global_mean = float(history["global_mean"])
    smoothing = float(history["m"])

    for name, key_values in keys.items():
        lookup = history[name]
        te_values = np.empty(len(key_values), dtype=np.float32)
        counts = np.empty(len(key_values), dtype=np.float32)
        for i, key in enumerate(key_values):
            stats = lookup.get(key.item() if isinstance(key, np.generic) else key)
            if stats is None:
                total, count = 0.0, 0.0
            else:
                total, count = float(stats["sum"]), float(stats["count"])
            te_values[i] = (total + smoothing * global_mean) / (count + smoothing)
            counts[i] = count
        X[f"te_{name}"] = te_values
        X[f"n_{name}"] = counts
    return X


def predict_service_times_from_artifacts(
    route: Mapping[str, Any],
    artifacts_dir: str | Path,
) -> np.ndarray:
    """Return float32 array of length n in seconds (index 0 depot is always 0.0)."""
    n = int(route["n"])
    if n < 1:
        raise ValueError("Route must contain at least the depot.")
    for key in ("lat", "lng", "packages", "volume", "maxvol", "zone_raw"):
        if len(route[key]) != n:
            raise ValueError(f"Route field '{key}' length {len(route[key])} != expected {n}.")

    service_times = np.zeros(n, dtype=np.float32)
    if n == 1:
        return service_times

    model, feature_cols, cat_mappings, history = load_tier2_artifacts(artifacts_dir)
    X = _build_structural_features(route)
    X = _add_history_features(X, history)

    for col, mapping in cat_mappings.items():
        if col not in X.columns:
            raise ValueError(f"Categorical feature '{col}' was not generated.")
        encoded = X[col].astype(str).map(mapping)
        unknown_count = int(encoded.isna().sum())
        if unknown_count:
            logger.warning("%d unseen values in Tier 2 feature '%s'; encoding as -1.", unknown_count, col)
        X[col] = encoded.fillna(-1).astype(np.int32)

    missing = [col for col in feature_cols if col not in X.columns]
    if missing:
        raise ValueError(f"Missing Tier 2 model features: {missing}")

    X = X[feature_cols]
    if not np.isfinite(X.to_numpy(dtype=np.float64)).all():
        raise ValueError("Tier 2 features contain non-finite values.")

    predictions_log = np.asarray(model.predict(X), dtype=np.float64).reshape(-1)
    predictions_seconds = np.maximum(np.expm1(predictions_log), 0.0)
    if len(predictions_seconds) != n - 1:
        raise ValueError("Tier 2 prediction count does not match delivery stops.")

    service_times[1:] = predictions_seconds.astype(np.float32)
    if not np.isfinite(service_times).all():
        raise ValueError("Tier 2 predictions contain non-finite values.")
    return service_times