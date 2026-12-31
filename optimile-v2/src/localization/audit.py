"""Data readiness audit for normalized route manifests, without training."""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Iterable

from .schema import RouteManifest


def audit_manifests(manifests: Iterable[RouteManifest]) -> dict:
    """Summarize coverage and flag repeated source/route identities across splits."""
    route_counts, stop_counts, sources = Counter(), Counter(), Counter()
    coverage = Counter()
    identities = defaultdict(list)
    total_routes = total_stops = 0
    largest_route = 0
    for manifest in manifests:
        total_routes += 1
        total_stops += len(manifest.stops)
        largest_route = max(largest_route, len(manifest.stops))
        route_counts[manifest.split] += 1
        stop_counts[manifest.split] += len(manifest.stops)
        sources[manifest.source_kind] += 1
        identities[(manifest.source_name, manifest.route_id)].append(manifest.split)
        coverage["routes_with_driver_order"] += manifest.driver_order is not None
        coverage["routes_with_departure_date_and_time"] += (
            manifest.departure_date is not None and manifest.departure_time is not None
        )
        for stop in manifest.stops:
            coverage["stops_with_package_features"] += all(
                x is not None for x in (stop.packages, stop.volume_cm3, stop.max_pkg_volume_cm3)
            )
            coverage["stops_with_zone"] += stop.zone_id is not None
            coverage["stops_with_planned_service_label"] += stop.planned_service_seconds is not None
            coverage["stops_with_observed_service_label"] += stop.observed_service_seconds is not None
            coverage["stops_with_known_window_status"] += stop.has_time_window is not None
            coverage["stops_with_window_bounds"] += stop.tw_start_h is not None
    duplicates = [{"source_name": source, "route_id": route_id, "splits": splits}
                  for (source, route_id), splits in sorted(identities.items()) if len(splits) > 1]
    leakage = [entry for entry in duplicates if len(set(entry["splits"])) > 1]
    return {
        "routes": total_routes, "delivery_stops": total_stops, "largest_route": largest_route,
        "routes_by_split": dict(route_counts), "stops_by_split": dict(stop_counts),
        "routes_by_source_kind": dict(sources), "coverage_counts": dict(coverage),
        "coverage_pct": {key: (100 * count / (total_routes if key.startswith("routes_") else total_stops)
                              if (total_routes if key.startswith("routes_") else total_stops) else None)
                         for key, count in coverage.items()},
        "duplicate_identities": duplicates, "cross_split_identities": leakage,
        "note": "Identity checks use source_name + route_id; cross-source aliases and spatial/temporal leakage require source-specific review.",
    }
