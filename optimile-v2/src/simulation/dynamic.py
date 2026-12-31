"""Checkpoint-based, local experimental dynamic dispatch.

Vehicle checkpoints are advanced by explicitly completing a delivery. Each
vehicle starts re-planning at its latest stop and own estimated clock. Orders
stay on the vehicle carrying them; newly added parcels must be available on
the selected vehicle. No implicit mid-route pickup, parcel transfer or GPS.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timedelta
import math

import numpy as np

from src.localization.schema import Depot, RouteManifest, Stop, TravelMatrix
from src.routing.fleet import solve_fleet
from src.routing.schedule import evaluate_schedule
from .map_paths import planning_road_costs, route_lines
from .predictor import _artifact, predict_travel_matrix, predict_service
from .traffic import adjusted_graph, in_area, scenario

MAX_ORDERS = 100
COLORS = ["#3478f6", "#f39a36", "#15a06e", "#9867df", "#e35a86", "#9b9c28"]


def dispatch_seed(manifest, capacities, sequences, enforce_windows):
    # Only operational features: never expose synthetic outcome labels/driver order.
    clean = replace(manifest, driver_order=None, stops=tuple(
        replace(s, observed_service_seconds=None, planned_service_seconds=None) for s in manifest.stops))
    return {"manifest": clean.to_dict(), "capacities": list(capacities),
            "assignments": {label: list(order[1:]) for label, order, _ in sequences},
            "enforce_windows": enforce_windows}


def start(seed):
    manifest = RouteManifest.from_dict(seed["manifest"])
    caps = seed["capacities"]
    assigned = seed["assignments"]
    if (len(manifest.stops) > MAX_ORDERS or not isinstance(caps, list) or not 1 <= len(caps) <= 6
            or not isinstance(assigned, dict) or not isinstance(seed["enforce_windows"], bool)):
        raise ValueError("Invalid dynamic dispatch seed.")
    if any(not isinstance(cap, (float, int)) or isinstance(cap, bool) or not math.isfinite(cap)
           or not 1 <= cap <= 100_000_000 for cap in caps):
        raise ValueError("Invalid fleet capacity.")
    ids = [f"Vehicle {i + 1}" for i in range(len(caps))]
    if set(assigned) - set(ids) or not all(isinstance(v, list) for v in assigned.values()):
        raise ValueError("Invalid vehicle assignments.")
    expected = {s.stop_id for s in manifest.stops}
    actual = [x for v in assigned.values() for x in v]
    if any(s.startswith("__origin_") for s in expected):
        raise ValueError("Reserved vehicle checkpoint identifier used as a delivery ID.")
    if len(actual) != len(expected) or set(actual) != expected:
        raise ValueError("Each order must belong to exactly one vehicle.")
    if any(not in_area(p.lat, p.lng) for p in (manifest.depot, *manifest.stops)):
        raise ValueError("Dispatch points must be inside the supported Cairo area.")
    orders = {s.stop_id: {"stop": s, "status": "pending", "vehicle": v}
              for v in ids for s in manifest.stops if s.stop_id in assigned.get(v, [])}
    fleet = {v: {"capacity_cm3": float(cap), "lat": manifest.depot.lat, "lng": manifest.depot.lng,
                 "ready_seconds": 0., "completed": 0, "color": COLORS[i]}
             for i, (v, cap) in enumerate(zip(ids, caps))}
    return {"manifest": manifest, "orders": orders, "fleet": fleet, "traffic": {"source": "static"},
            "enforce_windows": seed["enforce_windows"], "revision": 0, "counter": 0}


def remaining_volume(state, vehicle):
    # Cancelled parcels remain aboard until a depot/unload event (not modelled).
    return math.fsum(math.ceil(o["stop"].volume_cm3 or 0) for o in state["orders"].values()
                     if o["vehicle"] == vehicle and o["status"] != "completed")


def shifted_manifest(state, vehicle, stops):
    m = state["manifest"]
    v = state["fleet"][vehicle]
    ready = v["ready_seconds"]
    old = datetime.fromisoformat(m.departure_date + "T" + m.departure_time)
    now = old + timedelta(seconds=ready)
    # Offset all delivery windows to the vehicle's current clock. Expired
    # windows stay expired, never silently widened.
    shifted = tuple(replace(s, tw_start_h=s.tw_start_h - ready / 3600 if s.tw_start_h is not None else None,
                            tw_end_h=s.tw_end_h - ready / 3600 if s.tw_end_h is not None else None)
                    for s in stops)
    depot = Depot(m.depot.code, v["lat"], v["lng"], m.depot.region, f"__origin_{vehicle}")
    return replace(m, depot=depot, stops=shifted, driver_order=None,
                   departure_date=now.date().isoformat(), departure_time=now.time().isoformat())


def plan(state, graph, artifacts, *, previous=None, stabilize=False):
    """Keep original ML contracts. Traffic delay modifies the predicted matrix,
    not the model's static-road features; Tier 3 uses the resulting costs."""
    weighted, traffic = adjusted_graph(graph, state["traffic"])
    root = state["manifest"]
    points = [{"id": root.depot.node_id, "lat": root.depot.lat, "lng": root.depot.lng, "depot": True}]
    paths, routes, cards, pending = [], [], [], []
    total_drive = service = duration = peak = delay = 0.
    total_capacity = len(state["fleet"])
    previous_cards = {c["vehicle"]: c for c in (previous or {}).get("fleet", [])}
    kept_orders = reordered = 0
    for vehicle, v in state["fleet"].items():
        if remaining_volume(state, vehicle) > math.floor(v["capacity_cm3"]):
            raise ValueError(f"{vehicle} cannot carry the remaining parcels with its configured capacity.")
        stops = [o["stop"] for o in state["orders"].values() if o["vehicle"] == vehicle and o["status"] == "pending"]
        origin_id = f"__origin_{vehicle}"
        points.append({"id": origin_id, "lat": v["lat"], "lng": v["lng"], "depot": True,
                       "vehicle_origin": True, "vehicle": vehicle, "color": v["color"]})
        ready = v["ready_seconds"]
        reserved = sum(math.ceil(o["stop"].volume_cm3 or 0) for o in state["orders"].values()
                       if o["vehicle"] == vehicle and o["status"] == "cancelled")
        c = {"vehicle": vehicle, "color": v["color"], "pending": len(stops),
             "completed": v["completed"], "ready_seconds": ready, "available_cm3": max(0., math.floor(v["capacity_cm3"]) - remaining_volume(state, vehicle)),
             "reserved_cancelled_cm3": reserved, "sequence": [origin_id], "schedule": [],
             "drive_seconds": 0., "finish_seconds": ready}
        peak = max(peak, ready)
        if not stops:
            cards.append(c)
            continue
        m = shifted_manifest(state, vehicle, stops)
        base, additional, blocked = planning_road_costs(graph, weighted, m)
        normal = predict_travel_matrix(m, base, _artifact(artifacts, "tier1"))
        costs = TravelMatrix(m.node_ids, normal.values + additional, "model_prediction",
                             "Simulation-trained travel estimates plus traffic snapshot delta")
        planned = predict_service(m, _artifact(artifacts, "tier2"))
        available_for_pending = max(1., v["capacity_cm3"] - reserved)
        prior = previous_cards.get(vehicle) if stabilize else None
        fixed_order = prior["sequence"] if prior else None
        fixed_schedule = None
        idx = {k:i for i,k in enumerate(m.node_ids)}
        if (fixed_order and fixed_order[0] == m.depot.node_id and set(fixed_order) == set(m.node_ids)
                and not any(blocked[idx[a],idx[b]] for a,b in zip(fixed_order,fixed_order[1:]))):
            candidate = evaluate_schedule(planned, costs, fixed_order)
            if candidate["completion_seconds"] is not None and (
                not state["enforce_windows"] or candidate["window_feasible"] is True
            ):
                fixed_schedule = candidate
        # Preserve a feasible delivery sequence for small snapshot changes.
        # Geometry still follows the updated weighted road graph, and every ETA
        # is recalculated even when stop ordering is unchanged.
        if fixed_schedule is not None and abs(fixed_schedule["drive_seconds"] - prior["drive_seconds"]) < max(60., .05 * prior["drive_seconds"]):
            order, schedule = fixed_order, fixed_schedule
            drive_seconds = fixed_schedule["drive_seconds"]
        else:
            result = solve_fleet(planned, costs, [{"vehicle_id": vehicle, "capacity_cm3": available_for_pending}],
                                 capacity_only=not state["enforce_windows"], time_limit_seconds=1, blocked_arcs=blocked)
            if result["status"] != "feasible":
                if fixed_schedule is None:
                    raise ValueError(f"{vehicle}: {result.get('reason', 'No feasible remaining route.')} Previous dispatch unchanged.")
                order, schedule = fixed_order, fixed_schedule
                drive_seconds = fixed_schedule["drive_seconds"]
            else:
                solution = result["vehicle_routes"][0]
                order = solution["sequence"]
                schedule = solution["schedule"] or evaluate_schedule(planned, costs, order)
                drive_seconds = solution["drive_seconds"]
                # Reordering must materially improve driving time, unless the
                # prior order was infeasible under required time windows.
                if fixed_schedule is not None and fixed_schedule["drive_seconds"] - drive_seconds < max(30., .02 * fixed_schedule["drive_seconds"]):
                    order, schedule = fixed_order, fixed_schedule
                    drive_seconds = fixed_schedule["drive_seconds"]
        if prior is not None:
            if order == fixed_order:
                kept_orders += 1
            else:
                reordered += 1
        if schedule["completion_seconds"] is None:
            raise ValueError("Remaining route timing is unavailable.")
        rows = []
        by_stop = {s.stop_id: s for s in planned.stops}
        idx = {k:i for i,k in enumerate(m.node_ids)}
        delta = sum(float(additional[idx[a],idx[b]]) for a,b in zip(order,order[1:]))
        for number, (origin, row) in enumerate(zip(order, schedule["stops"]), v["completed"] + 1):
            sid = row["stop_id"]
            stop = by_stop[sid]
            original = state["orders"][sid]["stop"]
            record = {**row, **{k: row[k] + ready for k in (
                "arrival_seconds", "service_start_seconds", "departure_seconds")}, "order": number,
                      "vehicle": vehicle, "color": v["color"], "packages": stop.packages,
                      "traffic_delay_seconds": float(additional[idx[origin], idx[sid]]),
                      "volume_cm3": stop.volume_cm3, "has_time_window": original.has_time_window,
                      "tw_start_h": original.tw_start_h, "tw_end_h": original.tw_end_h}
            rows.append(record)
            pending.append(record)
            points.append({"id": sid, "lat": stop.lat, "lng": stop.lng, "packages": stop.packages,
                           "volume_cm3": stop.volume_cm3, "service_seconds": row["service_seconds"],
                           "vehicle": vehicle, "order": number, "color": v["color"],
                           "eta_seconds": record["arrival_seconds"], "has_time_window": original.has_time_window,
                           "tw_start_h": original.tw_start_h, "tw_end_h": original.tw_end_h})
        c.update(sequence=order, schedule=rows, drive_seconds=drive_seconds,
                 finish_seconds=ready + schedule["completion_seconds"])
        geometry = route_lines(weighted, m, [(vehicle, order, v["color"])], max_background_edges=1000)
        paths.extend(geometry["paths"])
        routes.append({"vehicle": vehicle, "sequence": order, "color": v["color"]})
        total_drive += drive_seconds
        service += sum(row["service_seconds"] for row in rows)
        delay += delta
        duration += schedule["completion_seconds"]
        peak = max(peak, c["finish_seconds"])
        cards.append(c)
    if stabilize:
        traffic.update(kept_order_vehicles=kept_orders, reordered_vehicles=reordered)
    completed = []
    cancelled = []
    history = []
    for sid, o in state["orders"].items():
        s = o["stop"]
        if o["status"] != "pending":
            history.append({"stop_id": sid, "vehicle": o["vehicle"], "packages": s.packages,
                            "status": o["status"], "checkpoint_seconds": o.get("checkpoint_seconds"),
                            "order": o.get("completed_order")})
        if o["status"] == "completed":
            completed.append(sid)
            points.append({"id": sid, "lat": s.lat, "lng": s.lng, "completed": True,
                           "vehicle": o["vehicle"], "packages": s.packages, "order": o.get("completed_order")})
        elif o["status"] == "cancelled":
            cancelled.append(sid)
    return {"status": "dynamic", "dynamic": True, "input_kind": root.source_kind,
            "route_id": root.route_id, "departure_date": root.departure_date, "departure_time": root.departure_time,
            "routes": routes, "stops": points, "map": {"paths": paths, "roads": []},
            "fleet": cards, "pending": pending, "completed": completed, "cancelled": cancelled, "history": history,
            "traffic": traffic, "revision": state["revision"], "enforce_windows": state["enforce_windows"],
            "metrics": {"remaining_duration_seconds": duration, "remaining_drive_seconds": total_drive,
                        "remaining_service_seconds": service, "finish_seconds": peak,
                        "pending": len(pending), "active_vehicles": len(routes), "fleet_size": total_capacity,
                        "traffic_delay_seconds": delay}}




def prepared_initial_result(state, optimized, traffic_delta=None):
    """Convert a server-produced feasible Optimize result into a dispatch.

    The exact existing schedules and geometry are reused. Client-supplied
    schedule data is never trusted; the API retains this object server-side.
    """
    root = state["manifest"]
    if optimized["status"] != "feasible" or optimized.get("map") is None:
        return None
    p = optimized["plan"]
    schedules = {v["vehicle_id"]: v.get("schedule") or v.get("diagnostic_schedule")
                 for v in p.get("vehicle_routes", [])}
    if "vehicle_routes" not in p:
        schedules["Vehicle 1"] = p.get("schedule")
    orders = {r["vehicle"]: r["sequence"] for r in optimized["routes"]}
    idx = {node: i for i, node in enumerate(root.node_ids)}
    points = [{"id": root.depot.node_id, "lat": root.depot.lat, "lng": root.depot.lng, "depot": True}]
    cards, pending, routes = [], [], []
    for vehicle, v in state["fleet"].items():
        origin = f"__origin_{vehicle}"
        points.append({"id": origin, "lat": v["lat"], "lng": v["lng"], "depot": True,
                       "vehicle_origin": True, "vehicle": vehicle, "color": v["color"]})
        available = math.floor(v["capacity_cm3"]) - remaining_volume(state, vehicle)
        if available < 0:
            return None
        order = orders.get(vehicle, [root.depot.node_id])
        expected = {sid for sid, o in state["orders"].items() if o["vehicle"] == vehicle}
        if order[0] != root.depot.node_id or set(order[1:]) != expected or len(order) != len(expected) + 1:
            return None
        card = {"vehicle": vehicle, "color": v["color"], "pending": len(expected), "completed": 0,
                "ready_seconds": 0., "available_cm3": available, "reserved_cancelled_cm3": 0,
                "sequence": [origin, *order[1:]], "schedule": [], "drive_seconds": 0., "finish_seconds": 0.}
        cards.append(card)
        if not expected:
            continue
        schedule = schedules.get(vehicle)
        if (not schedule or schedule["completion_seconds"] is None
                or (state["enforce_windows"] and schedule["window_feasible"] is not True)
                or [r["stop_id"] for r in schedule["stops"]] != order[1:]):
            return None
        for number, (previous_id, row) in enumerate(zip(order, schedule["stops"]), 1):
            sid = row["stop_id"]
            stop = state["orders"][sid]["stop"]
            record = {**row, "order": number, "vehicle": vehicle, "color": v["color"],
                      "packages": stop.packages, "volume_cm3": stop.volume_cm3,
                      "has_time_window": stop.has_time_window, "tw_start_h": stop.tw_start_h,
                      "tw_end_h": stop.tw_end_h, "traffic_delay_seconds":
                          0. if traffic_delta is None else float(traffic_delta[idx[previous_id], idx[sid]])}
            card["schedule"].append(record)
            pending.append(record)
            points.append({"id": sid, "lat": stop.lat, "lng": stop.lng, "packages": stop.packages,
                           "volume_cm3": stop.volume_cm3, "service_seconds": row["service_seconds"],
                           "vehicle": vehicle, "order": number, "color": v["color"],
                           "eta_seconds": row["arrival_seconds"], "has_time_window": stop.has_time_window,
                           "tw_start_h": stop.tw_start_h, "tw_end_h": stop.tw_end_h})
        card["drive_seconds"] = schedule["drive_seconds"]
        card["finish_seconds"] = schedule["completion_seconds"]
        routes.append({"vehicle": vehicle, "sequence": card["sequence"], "color": v["color"]})
    return {"status": "dynamic", "dynamic": True, "input_kind": root.source_kind,
            "route_id": root.route_id, "departure_date": root.departure_date, "departure_time": root.departure_time,
            "routes": routes, "stops": points, "map": {"paths": deepcopy(optimized["map"]["paths"]), "roads": []},
            "fleet": cards, "pending": pending, "completed": [], "cancelled": [], "history": [],
            "traffic": deepcopy(optimized["traffic"]), "revision": 0, "enforce_windows": state["enforce_windows"],
            "metrics": {"remaining_duration_seconds": math.fsum(c["finish_seconds"] for c in cards),
                        "remaining_drive_seconds": math.fsum(c["drive_seconds"] for c in cards),
                        "remaining_service_seconds": math.fsum(r["service_seconds"] for r in pending),
                        "finish_seconds": max(c["finish_seconds"] for c in cards),
                        "pending": len(pending), "active_vehicles": len(routes), "fleet_size": len(cards),
                        "traffic_delay_seconds": math.fsum(r["traffic_delay_seconds"] for r in pending)}}


def advance_checkpoint(draft, previous, vehicle, row):
    """Consume the already-planned next leg, without rerunning the optimizer.

    Completion explicitly follows the estimated schedule. New deliveries,
    cancellations, or fresh traffic still invoke the full constraint solver.
    """
    result = deepcopy(previous)
    v = draft["fleet"][vehicle]
    sid = row["stop_id"]
    card = next(c for c in result["fleet"] if c["vehicle"] == vehicle)
    origin_id = card["sequence"][0]
    remaining = card["schedule"][1:]
    card.update(
        pending=len(remaining), completed=v["completed"], ready_seconds=v["ready_seconds"],
        available_cm3=max(0., math.floor(v["capacity_cm3"]) - remaining_volume(draft, vehicle)),
        sequence=[origin_id, *card["sequence"][2:]], schedule=remaining,
        drive_seconds=math.fsum(r["drive_seconds"] for r in remaining),
        finish_seconds=remaining[-1]["departure_seconds"] if remaining else v["ready_seconds"],
    )
    result["pending"] = [r for r in result["pending"] if r["stop_id"] != sid]
    result["completed"].append(sid)
    stop = draft["orders"][sid]["stop"]
    result["history"].append({"stop_id": sid, "vehicle": vehicle, "packages": stop.packages,
                              "status": "completed", "checkpoint_seconds": row["departure_seconds"],
                              "order": row["order"]})
    points = []
    for point in result["stops"]:
        if point["id"] == origin_id:
            points.append({**point, "lat": v["lat"], "lng": v["lng"]})
        elif point["id"] == sid:
            points.append({"id": sid, "lat": stop.lat, "lng": stop.lng, "completed": True,
                           "vehicle": vehicle, "packages": stop.packages, "order": row["order"]})
        else:
            points.append(point)
    result["stops"] = points
    result["routes"] = [
        {**r, "sequence": card["sequence"]} if r["vehicle"] == vehicle else r
        for r in result["routes"] if r["vehicle"] != vehicle or remaining
    ]
    paths = []
    for path in result["map"]["paths"]:
        if path["vehicle"] != vehicle:
            paths.append(path)
            continue
        if not remaining:
            continue
        # A planned road polyline stores each stop's boundary index. Slice it
        # exactly at the completed checkpoint, retaining all remaining geometry.
        boundaries = path["stop_path_indices"]
        if not boundaries or boundaries[0]["stop_id"] != sid:
            raise RuntimeError("Planned road geometry does not match the completed stop.")
        cut = boundaries[0]["path_index"]
        tail = path["path"][cut:]
        if len(tail) > 1:
            paths.append({**path, "path": tail, "stop_path_indices": [
                {**b, "path_index": b["path_index"] - cut} for b in boundaries[1:]
            ]})
    result["map"]["paths"] = paths
    cards = result["fleet"]
    pending = result["pending"]
    result["metrics"] = {
        "remaining_duration_seconds": math.fsum(c["finish_seconds"] - c["ready_seconds"] for c in cards),
        "remaining_drive_seconds": math.fsum(c["drive_seconds"] for c in cards),
        "remaining_service_seconds": math.fsum(r["service_seconds"] for r in pending),
        "finish_seconds": max(c["finish_seconds"] for c in cards),
        "pending": len(pending), "active_vehicles": len(result["routes"]), "fleet_size": len(cards),
        "traffic_delay_seconds": math.fsum(r["traffic_delay_seconds"] for r in pending),
    }
    result["revision"] = draft["revision"]
    return result


def apply(state, previous, event, graph, artifacts, live_snapshot=None):
    """Atomic updates. Caller stores the resulting state only after success."""
    draft = deepcopy(state)
    kind = event["kind"]
    vehicle = event.get("vehicle")
    if kind == "complete":
        card = next((x for x in previous["fleet"] if x["vehicle"] == vehicle), None)
        if card is None or not card["schedule"]:
            raise ValueError("Choose a vehicle with a pending next stop.")
        row = card["schedule"][0]
        if event.get("stop_id") is not None and event["stop_id"] != row["stop_id"]:
            raise ValueError("Next delivery changed. Refresh before completing this stop.")
        o = draft["orders"][row["stop_id"]]
        if o["status"] != "pending":
            raise ValueError("Order has already been processed.")
        o["status"] = "completed"
        o["checkpoint_seconds"] = row["departure_seconds"]
        o["completed_order"] = row["order"]
        v = draft["fleet"][vehicle]
        v.update(lat=o["stop"].lat, lng=o["stop"].lng, ready_seconds=row["departure_seconds"],
                 completed=v["completed"] + 1)
        draft["revision"] += 1
        return draft, advance_checkpoint(draft, previous, vehicle, row)
    elif kind == "cancel":
        o = draft["orders"].get(event.get("stop_id"))
        if not o or o["status"] != "pending":
            raise ValueError("Only a remaining order can be cancelled.")
        o["status"] = "cancelled"
        o["checkpoint_seconds"] = draft["fleet"][o["vehicle"]]["ready_seconds"]
    elif kind == "add":
        if vehicle not in draft["fleet"] or len(draft["orders"]) >= MAX_ORDERS:
            raise ValueError("Select a vehicle and stay within 100 dispatch records.")
        s = event["stop"]
        if not in_area(s["lat"], s["lng"]):
            raise ValueError("New orders must be inside the Cairo routing area.")
        while True:
            draft["counter"] += 1
            sid = f"NEW-{draft['counter']:03d}"
            if sid not in draft["orders"] and sid != draft["manifest"].depot.node_id:
                break
        stop = Stop(sid, s["lat"], s["lng"], s["packages"], s["volume_cm3"], s["max_pkg_volume_cm3"],
                    f"GRID_{int((s['lat']-30.02)/.01):02d}_{int((s['lng']-31.20)/.01):02d}",
                    s.get("tw_start_h") is not None, s.get("tw_start_h"), s.get("tw_end_h"))
        if stop.packages is None or stop.packages < 1 or not stop.volume_cm3 or not stop.max_pkg_volume_cm3:
            raise ValueError("Enter a positive parcel count and volume.")
        draft["orders"][sid] = {"stop": stop, "status": "pending", "vehicle": vehicle}
    elif kind == "traffic_sim":
        draft["traffic"] = scenario(event["lat"], event["lng"], event["radius_m"], event["multiplier"])
    elif kind == "traffic_clear":
        draft["traffic"] = {"source": "static"}
    elif kind == "traffic_live":
        if live_snapshot is None:
            raise ValueError("No live snapshot available.")
        draft["traffic"] = live_snapshot
    else:
        raise ValueError("Unknown dispatch event.")
    draft["revision"] += 1
    result = plan(draft, graph, artifacts, previous=previous, stabilize=kind == "traffic_live")
    return draft, result
