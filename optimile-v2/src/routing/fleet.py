"""Experimental heterogeneous-capacity, common-depot fleet baseline.

All delivery stops belong to one planning wave. No pickup, split deliveries,
multiple depots, return trips, live traffic or trained PPO fleet agent is claimed.
"""
from __future__ import annotations

from dataclasses import replace
import math

import numpy as np

from src.localization.schema import RouteManifest, TravelMatrix, finite, identifier
from .schedule import evaluate_schedule


def automatic_capacity(manifest, vehicle_count):
    # Match the solver's conservative rounding, then construct a feasible
    # volume-only packing. A mean with headroom alone cannot guarantee that
    # indivisible stops fit into the selected number of vehicles.
    demands = sorted(
        (math.ceil(s.volume_cm3 or 0) for s in manifest.stops), reverse=True
    )
    loads = [0] * vehicle_count
    for demand in demands:
        smallest = loads.index(min(loads))
        loads[smallest] += demand
    return max(1, math.ceil(sum(demands) / vehicle_count * 1.35), max(loads))


def solve_fleet(manifest: RouteManifest, matrix: TravelMatrix, vehicles, *,
                capacity_only=False, assumed_service_seconds=None, time_limit_seconds=5,
                blocked_arcs=None):
    if not isinstance(vehicles,list) or not 1 <= len(vehicles) <= 50:
        raise ValueError('Provide 1–50 vehicles with explicit capacities.')
    if isinstance(time_limit_seconds,bool) or not isinstance(time_limit_seconds,int) or not 1 <= time_limit_seconds <= 300:
        raise ValueError('Solver time limit must be an integer from 1 to 300 seconds.')
    if not isinstance(capacity_only,bool):
        raise ValueError('capacity_only must be boolean.')
    fallback=finite(assumed_service_seconds,'assumed_service_seconds',minimum=0,optional=True)
    if capacity_only and fallback is not None:
        raise ValueError('Service duration is unused in capacity-only mode.')
    ids=[];capacity=[]
    for row in vehicles:
        if not isinstance(row,dict) or set(row)!={'vehicle_id','capacity_cm3'}:
            raise ValueError('Each vehicle requires vehicle_id and capacity_cm3.')
        ids.append(identifier(row['vehicle_id'],'vehicle_id'))
        cap=finite(row['capacity_cm3'],'capacity_cm3',minimum=1,maximum=2**55)
        capacity.append(cap)
    if len(set(ids))!=len(ids):
        raise ValueError('Vehicle IDs must be unique.')
    matrix=matrix.aligned(manifest.node_ids)
    n=len(manifest.node_ids);m=len(ids)
    blocked = np.zeros((n,n), dtype=bool) if blocked_arcs is None else np.asarray(blocked_arcs)
    if blocked.shape != (n,n) or blocked.dtype != np.bool_ or blocked.diagonal().any():
        raise ValueError("Invalid directed road availability mask.")
    demand=[0.0];service=[0.0];windows=[None]
    for stop in manifest.stops:
        if stop.volume_cm3 is None:
            raise ValueError(f'Missing aggregate parcel volume at {stop.stop_id}; do not guess capacity utilization.')
        demand.append(finite(stop.volume_cm3,'volume_cm3',minimum=0,maximum=2**55))
        if not capacity_only:
            value=stop.planned_service_seconds if stop.planned_service_seconds is not None else fallback
            if value is None:
                raise ValueError(f'Missing planned service at {stop.stop_id}.')
            service.append(value)
            if stop.has_time_window is False:
                windows.append(None)
            elif stop.has_time_window is True and stop.tw_start_h is not None:
                windows.append((max(0.,stop.tw_start_h*3600),stop.tw_end_h*3600))
            else:
                raise ValueError(f'Unknown time window at {stop.stop_id}; choose capacity-only explicitly if appropriate.')
    # Round volumes conservatively to whole cm³; avoid integer overflow in sums.
    demands=[math.ceil(x) for x in demand];capacities=[math.floor(x) for x in capacity]
    if sum(demands)>=2**61 or sum(capacities)>=2**61:
        raise ValueError('Fleet volume exceeds safe integer bounds.')
    largest=max((max(b) for b in windows if b is not None),default=0.)
    horizon_seconds=max(0.,largest)+sum(service)+n*float(matrix.values.max())+1
    if not math.isfinite(horizon_seconds) or horizon_seconds*1000>=2**60:
        raise ValueError('Fleet times exceed safe solver bounds.')
    horizon=math.ceil(horizon_seconds*1000)
    window_ms=[None if b is None else (math.ceil(b[0]*1000),math.floor(b[1]*1000)) for b in windows]
    base={'route_id':manifest.route_id,'matrix_source_kind':matrix.source_kind,'matrix_source_name':matrix.source_name,
          'vehicle_count':m,'delivery_stops':n-1,'time_limit_seconds':time_limit_seconds,
          'capacity_only':capacity_only,'assumed_service_seconds':fallback,
          'scope':'Experimental single-depot open routes for multiple vehicles, static shared matrix and volume capacity. Minimizes total estimated driving time. No return trips or live traffic.',
          'constraint_scope':'Volume only; time windows and schedules ignored explicitly.' if capacity_only else 'Volume and service-start time windows; planned service only.'}
    def no_solution(reason):
        return {**base,'status':'no_solution_found','reason':reason}
    # Keep user-configured limits hard; explain precisely which check failed.
    volume_errors = []
    if sum(demands) > sum(capacities):
        volume_errors.append(
            f'Delivery volume needs {sum(demands) / 1000:,.3f} L, '
            f'but the fleet has only {sum(capacities) / 1000:,.3f} L.'
        )
    if max(demands) > max(capacities):
        largest_stop = manifest.node_ids[demands.index(max(demands))]
        volume_errors.append(
            f'Stop {largest_stop} needs {max(demands) / 1000:,.3f} L, '
            f'but the largest vehicle has only {max(capacities) / 1000:,.3f} L.'
        )
    if volume_errors:
        return no_solution(' '.join(volume_errors) + ' Increase capacity or adjust the fleet.')
    if any(b is not None and b[0]>b[1] for b in window_ms):
        return no_solution('One or more windows have no feasible nonnegative service-start time at millisecond resolution.')
    unavailable = [manifest.node_ids[j] for j in range(1,n)
                   if all(blocked[i,j] for i in range(n) if i != j)]
    if unavailable:
        return no_solution("No accessible road to delivery stop(s): " + ", ".join(unavailable[:6]) + ".")
    try:
        from ortools.constraint_solver import pywrapcp,routing_enums_pb2
    except ImportError as exc:
        raise RuntimeError('Install requirements.txt for OR-Tools.') from exc
    manager=pywrapcp.RoutingIndexManager(n+1,m,[0]*m,[n]*m)
    routing=pywrapcp.RoutingModel(manager)
    # Never assign an unreachable road leg. Dummy open-route ends remain allowed.
    for index in range(routing.Size()):
        i=manager.IndexToNode(index)
        for j in np.flatnonzero(blocked[i,1:])+1:
            routing.NextVar(index).RemoveValue(manager.NodeToIndex(int(j)))
    def drive(a,b):
        i,j=manager.IndexToNode(a),manager.IndexToNode(b)
        return 0 if i==n or j==n else math.ceil(float(matrix.values[i,j])*1000)
    routing.SetArcCostEvaluatorOfAllVehicles(routing.RegisterTransitCallback(drive))
    def load(a):
        i=manager.IndexToNode(a)
        return 0 if i==n else demands[i]
    routing.AddDimensionWithVehicleCapacity(routing.RegisterUnaryTransitCallback(load),0,capacities,True,'Volume')
    if not capacity_only:
        service_ms=[math.ceil(v*1000) for v in service]
        def elapsed(a,b):
            i=manager.IndexToNode(a)
            return drive(a,b)+(service_ms[i] if i<n else 0)
        routing.AddDimension(routing.RegisterTransitCallback(elapsed),horizon,horizon,True,'Schedule')
        dimension=routing.GetDimensionOrDie('Schedule')
        for node,bounds in enumerate(window_ms):
            if node and bounds is not None:
                dimension.CumulVar(manager.NodeToIndex(node)).SetRange(*bounds)
    params=pywrapcp.DefaultRoutingSearchParameters()
    params.first_solution_strategy=routing_enums_pb2.FirstSolutionStrategy.PARALLEL_CHEAPEST_INSERTION
    params.local_search_metaheuristic=routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    params.time_limit.seconds=time_limit_seconds
    solution=routing.SolveWithParameters(params)
    if solution is None:
        return no_solution('No feasible route found with currently accessible roads and configured constraints.' if blocked.any() else 'No candidate found within solver settings; infeasibility is not certified.')
    assigned=[];results=[]
    for k,vehicle_id in enumerate(ids):
        idx=routing.Start(k);seq=[]
        while not routing.IsEnd(idx):
            seq.append(manager.IndexToNode(idx));idx=solution.Value(routing.NextVar(idx))
        if not seq or seq[0]!=0 or any(i<=0 or i>=n for i in seq[1:]):
            raise RuntimeError('Fleet solver returned an invalid vehicle route.')
        if any(blocked[a,b] for a,b in zip(seq,seq[1:])):
            raise RuntimeError("Fleet solver selected an inaccessible road leg.")
        assigned.extend(seq[1:]);volume=math.fsum(demand[i] for i in seq)
        if volume>capacity[k]:
            raise RuntimeError('Fleet solution violated original volume capacity.')
        drive_seconds=math.fsum(float(matrix.values[a,b]) for a,b in zip(seq,seq[1:]))
        order=[manifest.node_ids[i] for i in seq]
        schedule=None
        if not capacity_only and len(seq)>1:
            subset=replace(manifest,stops=tuple(manifest.stops[i-1] for i in seq[1:]),driver_order=None)
            submatrix=TravelMatrix(tuple(order),matrix.values[np.ix_(seq,seq)],matrix.source_kind,matrix.source_name)
            schedule=evaluate_schedule(subset,submatrix,order,assumed_service_seconds=fallback)
            if schedule['window_feasible'] is not True:
                raise RuntimeError('Fleet solution failed independent timing verification.')
        results.append({'vehicle_id':vehicle_id,'used':len(seq)>1,'sequence':order,
                        'delivery_stops':len(seq)-1,'volume_cm3':volume,'capacity_cm3':capacity[k],
                        'capacity_utilization_pct':100*volume/capacity[k], 'drive_seconds':drive_seconds,
                        'schedule':schedule})
    if sorted(assigned)!=list(range(1,n)):
        raise RuntimeError('Fleet solution did not assign every delivery stop exactly once.')
    return {**base,'status':'feasible','used_vehicle_count':sum(r['used'] for r in results),
            'total_drive_seconds':math.fsum(r['drive_seconds'] for r in results),'vehicle_routes':results,
            'optimality':'Not certified; time-limited heuristic.'}
