"""Optional single-vehicle time-window baseline, separate from V1 and PPO.

Solve only with known/no windows and planned service durations (or an explicit
fallback). Historical observed service is not used to optimize future routes.
"""
from __future__ import annotations

import math

from src.localization.schema import RouteManifest, TravelMatrix, finite
from .algorithms import validate_sequence
from .schedule import evaluate_schedule


def solve_time_windows(manifest: RouteManifest, matrix: TravelMatrix, *,
                       assumed_service_seconds: float | None = None,
                       time_limit_seconds: int = 5) -> dict:
    if isinstance(time_limit_seconds,bool) or not isinstance(time_limit_seconds,int) or not 1 <= time_limit_seconds <= 300:
        raise ValueError('Solver time limit must be an integer from 1 to 300 seconds.')
    fallback=finite(assumed_service_seconds,'assumed_service_seconds',minimum=0,optional=True)
    matrix=matrix.aligned(manifest.node_ids)
    n=len(manifest.node_ids)
    services=[0]
    bounds=[None]
    for stop in manifest.stops:
        service=stop.planned_service_seconds if stop.planned_service_seconds is not None else fallback
        if service is None:
            raise ValueError(f'Missing planned service at {stop.stop_id}; provide an explicit assumption or known duration.')
        services.append(service)
        if stop.has_time_window is False:
            bounds.append(None)
        elif stop.has_time_window is True and stop.tw_start_h is not None:
            bounds.append((max(0.,stop.tw_start_h*3600.),stop.tw_end_h*3600.))
        else:
            raise ValueError(f'Unknown delivery window at {stop.stop_id}; do not assume unconstrained.')
    # Conservative integer milliseconds: never round a travel/service duration
    # down or shift a deadline later. Avoid overflowing OR-Tools int64.
    largest=max((max(x) for x in bounds if x is not None),default=0.)
    seconds=max(0.,largest)+sum(services)+float(matrix.values.max())*n+1.
    if not math.isfinite(seconds) or seconds*1000 >= 2**60:
        raise ValueError('Durations and window times exceed safe solver integer bounds.')
    horizon=math.ceil(seconds*1000)
    milliseconds=[math.ceil(x*1000) for x in services]
    window_ms=[None if b is None else (math.ceil(b[0]*1000),math.floor(b[1]*1000)) for b in bounds]
    base={'route_id':manifest.route_id,'matrix_source_kind':matrix.source_kind,'matrix_source_name':matrix.source_name,
          'time_limit_seconds':time_limit_seconds,'assumed_service_seconds':fallback,'enforce_windows':True,
          'scope':'Single vehicle, static open route; hard service-start windows, planned service. Minimizes estimated drive time, not measured savings.'}
    if any(b is not None and b[0]>b[1] for b in window_ms):
        return {**base,'status':'no_solution_found','reason':'A deadline precedes earliest service start at millisecond resolution.'}
    try:
        from ortools.constraint_solver import pywrapcp,routing_enums_pb2
    except ImportError as exc:
        raise RuntimeError('Install requirements.txt for OR-Tools.') from exc
    manager=pywrapcp.RoutingIndexManager(n+1,1,[0],[n])
    routing=pywrapcp.RoutingModel(manager)
    def drive(a,b):
        i,j=manager.IndexToNode(a),manager.IndexToNode(b)
        return 0 if i==n or j==n else math.ceil(float(matrix.values[i,j])*1000)
    def elapsed(a,b):
        i=manager.IndexToNode(a)
        return drive(a,b)+(milliseconds[i] if i<n else 0)
    routing.SetArcCostEvaluatorOfAllVehicles(routing.RegisterTransitCallback(drive))
    routing.AddDimension(routing.RegisterTransitCallback(elapsed),horizon,horizon,True,'Schedule')
    dim=routing.GetDimensionOrDie('Schedule')
    for node,bounds_ in enumerate(window_ms):
        if node and bounds_ is not None:
            dim.CumulVar(manager.NodeToIndex(node)).SetRange(*bounds_)
    params=pywrapcp.DefaultRoutingSearchParameters()
    params.first_solution_strategy=routing_enums_pb2.FirstSolutionStrategy.PARALLEL_CHEAPEST_INSERTION
    params.local_search_metaheuristic=routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    params.time_limit.seconds=time_limit_seconds
    solution=routing.SolveWithParameters(params)
    if solution is None:
        return {**base,'status':'no_solution_found','reason':'No feasible candidate found within solver settings; infeasibility is not certified.'}
    sequence=[]
    idx=routing.Start(0)
    while not routing.IsEnd(idx):
        sequence.append(manager.IndexToNode(idx));idx=solution.Value(routing.NextVar(idx))
    nodes=[manifest.node_ids[i] for i in validate_sequence(sequence,n)]
    diagnostic=evaluate_schedule(manifest,matrix,nodes,assumed_service_seconds=fallback)
    if diagnostic['window_feasible'] is not True:
        raise RuntimeError('Solver candidate failed independent original-cost schedule verification.')
    return {**base,'status':'feasible','sequence':nodes,'drive_seconds':diagnostic['drive_seconds'],'schedule':diagnostic,
            'optimality':'Not certified; time-limited heuristic.'}
