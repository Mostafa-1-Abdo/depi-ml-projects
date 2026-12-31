"""Build a small, labelled offline map from the same public OSM Egypt PBF.

This is a cartographic subset, not a routing network or vector-tile download.
Names, roads, water and places are directly sourced from OSM; no invented
street names. The derived map data is distributed under ODbL 1.0.
"""

from __future__ import annotations
import argparse, gzip, hashlib, json, math
from pathlib import Path

# A slightly wider cartographic window than the support for delivery routing.
BBOX = (29.995, 31.17, 30.135, 31.345)
ROAD_CLASSES = {
    "motorway": 0,
    "motorway_link": 0,
    "trunk": 0,
    "trunk_link": 0,
    "primary": 1,
    "primary_link": 1,
    "secondary": 2,
    "secondary_link": 2,
    "tertiary": 3,
    "tertiary_link": 3,
    "residential": 4,
    "unclassified": 4,
    "living_street": 4,
    "service": 5,
    "pedestrian": 5,
    "road": 5,
}
PLACE_ZOOM = {
    "city": 11,
    "town": 11,
    "suburb": 12,
    "quarter": 13,
    "neighbourhood": 14,
    "village": 13,
    "hamlet": 15,
    "locality": 15,
}
SOURCE = "https://download.geofabrik.de/africa/egypt-261201.osm.pbf"


def midpoint_and_length(path):
    lengths = [
        math.hypot((b[1] - a[1]) * math.cos(math.radians(a[0])), b[0] - a[0]) * 111_000
        for a, b in zip(path, path[1:])
    ]
    total = sum(lengths)
    half = total / 2
    for a, b, seg in zip(path, path[1:], lengths):
        if seg >= half and seg > 0:
            f = half / seg
            return [
                round(a[0] + f * (b[0] - a[0]), 5),
                round(a[1] + f * (b[1] - a[1]), 5),
            ], total
        half -= seg
    return list(path[len(path) // 2]), total


def simplify(points, tolerance=0.000018):
    if len(points) <= 2:
        return points
    a, b = points[0], points[-1]
    vx, vy = b[0] - a[0], b[1] - a[1]
    denom = vx * vx + vy * vy
    best = -1.0
    idx = 0
    for i, p in enumerate(points[1:-1], 1):
        t = (
            max(0.0, min(1.0, ((p[0] - a[0]) * vx + (p[1] - a[1]) * vy) / denom))
            if denom
            else 0.0
        )
        d = (p[0] - a[0] - t * vx) ** 2 + (p[1] - a[1] - t * vy) ** 2
        if d > best:
            best = d
            idx = i
    if best <= tolerance * tolerance:
        return [a, b]
    return simplify(points[: idx + 1], tolerance)[:-1] + simplify(
        points[idx:], tolerance
    )


def export(pbf, output, bbox=BBOX):
    import osmium

    south, west, north, east = bbox

    class Handler(osmium.SimpleHandler):
        def __init__(self):
            super().__init__()
            self.nodes = {}
            self.roads = {str(k): [] for k in range(6)}
            self.water = []
            self.areas = []
            self.labels = {}
            self.place_labels = []

        def name(self, tags):
            return tags.get("name:en") or tags.get("name") or tags.get("name:ar")

        def node(self, n):
            if not n.location.valid():
                return
            lat, lon = n.location.lat, n.location.lon
            if not (south <= lat <= north and west <= lon <= east):
                return
            pt = (round(lat, 5), round(lon, 5))
            self.nodes[n.id] = pt
            name = self.name(n.tags)
            place = n.tags.get("place")
            if name and place in PLACE_ZOOM:
                self.place_labels.append(
                    {
                        "name": name,
                        "coordinates": pt,
                        "zoom": PLACE_ZOOM[place],
                        "kind": "place",
                        "priority": 0 if place in {"city", "town"} else 1,
                    }
                )
            elif name and (
                n.tags.get("railway") in {"station", "halt"}
                or n.tags.get("tourism") in {"attraction", "museum"}
            ):
                self.place_labels.append(
                    {
                        "name": name,
                        "coordinates": pt,
                        "zoom": 16,
                        "kind": "poi",
                        "priority": 7,
                    }
                )

        def way(self, w):
            refs = [x.ref for x in w.nodes]
            if len(refs) < 2:
                return
            kind = w.tags.get("highway")
            name = self.name(w.tags)
            if kind in ROAD_CLASSES:
                cls = ROAD_CLASSES[kind]
                # Include unnamed local streets for accurate visual context. Only
                # labelled actual names are ever presented, and links are not labels.
                segment = []

                def append():
                    if len(segment) < 2:
                        return
                    path = simplify(segment)
                    if len(path) < 2:
                        return
                    self.roads[str(cls)].append(path)
                    if name and not kind.endswith("_link"):
                        point, length = midpoint_and_length(path)
                        if length < 30:
                            return
                        z = (12, 13, 14, 15, 16, 17)[cls]
                        # Keep one representative of each road name within roughly 0.7 km.
                        key = (name, round(point[0] / 0.006), round(point[1] / 0.006))
                        row = {
                            "name": name,
                            "coordinates": point,
                            "zoom": z,
                            "kind": "road",
                            "priority": cls + 2,
                            "length": length,
                        }
                        if (
                            key not in self.labels
                            or self.labels[key]["length"] < length
                        ):
                            self.labels[key] = row

                for i in refs:
                    point = self.nodes.get(i)
                    if point is None:
                        append()
                        segment = []
                    elif not segment or segment[-1] != point:
                        segment.append(point)
                append()
                return
            if w.tags.get("waterway") in {"river", "canal"}:
                segment = []
                for i in refs:
                    if i in self.nodes:
                        segment.append(self.nodes[i])
                    else:
                        if len(segment) > 1:
                            self.water.append(simplify(segment))
                        segment = []
                if len(segment) > 1:
                    self.water.append(simplify(segment))
                    if name:
                        point, length = midpoint_and_length(segment)
                        self.place_labels.append(
                            {
                                "name": name,
                                "coordinates": point,
                                "zoom": 13,
                                "kind": "water",
                                "priority": 2,
                            }
                        )
                return
            # Full closed polygons only: no fabricated clipping or geometry for
            # partial relation fragments. Areas are decorative cartography.
            area_kind = None
            if (
                w.tags.get("natural") == "water"
                or w.tags.get("waterway") == "riverbank"
            ):
                area_kind = "water"
            elif w.tags.get("leisure") in {"park", "garden", "recreation_ground"}:
                area_kind = "park"
            if (
                area_kind
                and len(refs) > 3
                and refs[0] == refs[-1]
                and all(i in self.nodes for i in refs)
            ):
                path = simplify([self.nodes[i] for i in refs])
                if len(path) >= 4:
                    self.areas.append({"kind": area_kind, "path": path})

    handler = Handler()
    handler.apply_file(str(pbf), locations=False)
    if not sum(map(len, handler.roads.values())):
        raise ValueError("No road ways in map extent.")
    labels = [
        {k: v for k, v in row.items() if k != "length"}
        for row in handler.labels.values()
    ] + handler.place_labels
    labels.sort(key=lambda row: (row["priority"], row["name"], row["coordinates"]))
    payload = {
        "schema_version": 1,
        "source": SOURCE,
        "source_sha256": hashlib.sha256(Path(pbf).read_bytes()).hexdigest(),
        "license": "Open Data Commons Open Database License (ODbL) 1.0; © OpenStreetMap contributors; source extract Geofabrik.",
        "bbox": list(bbox),
        "roads": handler.roads,
        "waterways": handler.water,
        "areas": handler.areas,
        "labels": labels,
        "scope": "Cartographic offline subset. Road geometry and names are public OSM data. Delivery optimization remains limited to the separate supported road graph.",
    }
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
    with path.open("wb") as f:
        with gzip.GzipFile(
            filename="", fileobj=f, mode="wb", compresslevel=9, mtime=0
        ) as z:
            z.write(data)
    print(
        "road ways",
        sum(map(len, handler.roads.values())),
        "labels",
        len(labels),
        "waterways",
        len(handler.water),
        "areas",
        len(handler.areas),
        "bytes",
        path.stat().st_size,
    )
    return payload


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pbf", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    export(a.pbf, a.output)
