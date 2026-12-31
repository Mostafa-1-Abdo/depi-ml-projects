"""Depot registry; the original V1 station vocabulary is deliberately fixed."""
from __future__ import annotations

import json
from pathlib import Path
from .schema import Depot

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


def legacy_depots() -> dict[str, Depot]:
    return {code: Depot(code=code, lat=lat, lng=lng, region="US")
            for code, (lat, lng) in DEPOT_COORDS.items()}


def load_depots(path: str | Path | None = None) -> dict[str, Depot]:
    """Load an explicit, separate registry; never expand the V1 model vocabulary."""
    if path is None:
        return legacy_depots()
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or set(payload) != {"depots"} or not isinstance(payload["depots"], list):
        raise ValueError("Depot configuration must contain a depots list.")
    result = {}
    for item in payload["depots"]:
        depot = Depot.from_dict(item)
        if depot.code in result:
            raise ValueError(f"Duplicate depot code: {depot.code}")
        result[depot.code] = depot
    if not result:
        raise ValueError("Depot registry is empty.")
    return result
