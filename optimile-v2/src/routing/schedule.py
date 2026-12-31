"""Evaluate temporal feasibility of a fixed open-route sequence.

This is diagnostic, not a constraint-aware optimizer. Times are relative to
route departure; a known window is a permissible service-start interval.
"""
from __future__ import annotations

from src.localization.schema import RouteManifest, TravelMatrix, finite


def evaluate_schedule(manifest: RouteManifest, matrix: TravelMatrix, sequence,
                      *, service_source: str = 'planned', assumed_service_seconds: float | None = None) -> dict:
    """Compute arrival, waiting, service, departure and lateness for each stop.

    Unknown windows/service remain explicitly unknown. Once service or potential
    waiting is unknown, downstream schedule times cannot be certified. Matrix
    driving costs are always known independently of the service schedule.
    """
    if service_source not in {'planned', 'observed'}:
        raise ValueError('service_source must be planned or observed.')
    assumption = finite(assumed_service_seconds, 'assumed_service_seconds', minimum=0, optional=True)
    order = tuple(sequence)
    if (len(order) != len(manifest.node_ids) or not order or order[0] != manifest.depot.node_id
            or len(set(order)) != len(order) or set(order) != set(manifest.node_ids)):
        raise ValueError('Sequence must start at the depot and visit every node exactly once.')
    matrix = matrix.aligned(manifest.node_ids)
    indices = {node: i for i, node in enumerate(manifest.node_ids)}
    stops = {stop.stop_id: stop for stop in manifest.stops}
    t = 0.0
    rows = []
    drive_total = 0.0
    unknown_windows = 0
    assumed_services = 0
    for origin, destination in zip(order, order[1:]):
        stop = stops[destination]
        drive = float(matrix.values[indices[origin], indices[destination]])
        drive_total += drive
        arrival = None if t is None else t + drive
        service = getattr(stop, f'{service_source}_service_seconds')
        provenance = service_source
        if service is None:
            service = assumption
            provenance = 'assumed' if service is not None else 'unknown'
            assumed_services += service is not None
        known_window = stop.has_time_window is True and stop.tw_start_h is not None
        no_window = stop.has_time_window is False
        unknown_windows += not (known_window or no_window)
        if arrival is None or not (known_window or no_window):
            start = wait = late = None
        elif known_window:
            start = max(arrival, stop.tw_start_h * 3600)
            wait = start - arrival
            late = max(0.0, start - stop.tw_end_h * 3600)
        else:
            start, wait, late = arrival, 0.0, 0.0
        t = None if start is None or service is None else start + service
        rows.append({'stop_id': destination, 'drive_seconds': drive, 'arrival_seconds': arrival,
                     'wait_seconds': wait, 'service_start_seconds': start, 'service_seconds': service,
                     'service_source': provenance, 'departure_seconds': t,
                     'lateness_seconds': late, 'window_status': 'known' if known_window else ('none' if no_window else 'unknown')})
    known_late = [r['lateness_seconds'] for r in rows if r['lateness_seconds'] is not None]
    all_windows_evaluated = all(row['lateness_seconds'] is not None for row in rows)
    return {'route_id': manifest.route_id, 'matrix_source_kind': matrix.source_kind,
            'matrix_source_name': matrix.source_name, 'service_source': service_source,
            'assumed_service_seconds': assumption, 'assumed_service_stop_count': assumed_services,
            'unknown_window_stop_count': unknown_windows, 'drive_seconds': drive_total,
            'completion_seconds': t, 'total_wait_seconds': sum(r['wait_seconds'] for r in rows) if all_windows_evaluated else None,
            'total_lateness_seconds': sum(known_late) if all_windows_evaluated else None,
            'known_late_stop_count': sum(x > 0 for x in known_late),
            'all_windows_evaluated': all_windows_evaluated,
            'window_feasible': False if any(x > 0 for x in known_late) else (True if all_windows_evaluated else None),
            'stops': rows,
            'scope': 'Diagnostic only; static open-route times, service-start windows relative to departure. Not a measured operating result or a constraint-aware optimizer.'}
