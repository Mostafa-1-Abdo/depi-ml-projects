"""Compare an OR-Tools fleet solver to a transparent greedy assignment heuristic."""
from __future__ import annotations

import math
import time
from dataclasses import replace

import numpy as np

from src.localization.schema import RouteManifest, TravelMatrix, finite, identifier
from .fleet import solve_fleet
from .schedule import evaluate_schedule


def _greedy_append(manifest, matrix, vehicles, *, capacity_only, assumed_service_seconds):
    """After shared input validation, append stops by deadline to cheapest feasible vehicle.

    Uses exact same common-depot open route, capacities, matrix and service/window
    assumptions as the solver. A failed greedy assignment is not proof of infeasibility.
    """
    matrix=matrix.aligned(manifest.node_ids)
    seqs=[[0] for _ in vehicles]
    # Apply the same conservative integer-capacity rule as the OR-Tools solver.
    used=[0]*len(vehicles)
    actual=[0.0]*len(vehicles)
    elapsed=[0.0]*len(vehicles)
    def window_end(i):
        stop=manifest.stops[i-1]
        return math.inf if capacity_only or stop.tw_end_h is None else stop.tw_end_h
    pending=sorted(range(1,len(manifest.node_ids)),key=lambda i:(window_end(i),i))
    for i in pending:
        stop=manifest.stops[i-1]
        demand=math.ceil(stop.volume_cm3)
        options=[]
        for j,vehicle in enumerate(vehicles):
            if used[j]+demand>math.floor(float(vehicle['capacity_cm3'])):
                continue
            drive=float(matrix.values[seqs[j][-1],i])
            arrival=elapsed[j]+drive
            finish=arrival
            if not capacity_only:
                start=max(arrival,stop.tw_start_h*3600) if stop.has_time_window else arrival
                if stop.has_time_window and start>stop.tw_end_h*3600:
                    continue
                service=stop.planned_service_seconds if stop.planned_service_seconds is not None else assumed_service_seconds
                finish=start+service
            options.append((drive,j,finish))
        if not options:
            return {'status':'no_solution_found','reason':'Greedy append could not assign every stop under the supplied constraints.',
                    'assigned_stop_count':sum(len(seq)-1 for seq in seqs),'total_drive_seconds':None}
        _,j,finish=min(options)
        seqs[j].append(i);used[j]+=demand;actual[j]+=stop.volume_cm3;elapsed[j]=finish
    routes=[];assigned=[]
    for j,seq in enumerate(seqs):
        order=[manifest.node_ids[i] for i in seq];assigned.extend(seq[1:])
        drive=math.fsum(float(matrix.values[a,b]) for a,b in zip(seq,seq[1:]))
        schedule=None
        if not capacity_only and len(seq)>1:
            local=replace(manifest,stops=tuple(manifest.stops[i-1] for i in seq[1:]),driver_order=None)
            submatrix=TravelMatrix(tuple(order),matrix.values[np.ix_(seq,seq)],matrix.source_kind,matrix.source_name)
            schedule=evaluate_schedule(local,submatrix,order,assumed_service_seconds=assumed_service_seconds)
            if schedule['window_feasible'] is not True:
                raise RuntimeError('Greedy solution failed independent schedule validation.')
        if actual[j]>float(vehicles[j]['capacity_cm3']):
            raise RuntimeError('Greedy solution violated original volume capacity.')
        routes.append({'vehicle_id':identifier(vehicles[j]['vehicle_id'],'vehicle_id'),'sequence':order,'delivery_stops':len(seq)-1,
                       'used':len(seq)>1,'drive_seconds':drive,'volume_cm3':actual[j],
                       'capacity_cm3':float(vehicles[j]['capacity_cm3']),'schedule':schedule})
    if sorted(assigned)!=list(range(1,len(manifest.node_ids))):
        raise RuntimeError('Greedy solution did not assign every stop exactly once.')
    return {'status':'feasible','vehicle_routes':routes,'used_vehicle_count':sum(r['used'] for r in routes),
            'total_drive_seconds':math.fsum(r['drive_seconds'] for r in routes)}


def compare_fleet(manifest: RouteManifest, matrix: TravelMatrix, vehicles, *, capacity_only=False,
                  assumed_service_seconds=None, time_limit_seconds=5):
    """Only compute improvement when both methods return validated feasible routes."""
    start=time.perf_counter()
    solver=solve_fleet(manifest,matrix,vehicles,capacity_only=capacity_only,
                      assumed_service_seconds=assumed_service_seconds,time_limit_seconds=time_limit_seconds)
    solver['elapsed_seconds']=time.perf_counter()-start
    # solve_fleet validates IDs, volume, service and windows even if it finds no route.
    start=time.perf_counter()
    greedy=_greedy_append(manifest,matrix,vehicles,capacity_only=capacity_only,assumed_service_seconds=finite(assumed_service_seconds,"assumed_service_seconds",minimum=0,optional=True))
    greedy['elapsed_seconds']=time.perf_counter()-start
    both=solver['status']=='feasible' and greedy['status']=='feasible'
    saved=greedy['total_drive_seconds']-solver['total_drive_seconds'] if both else None
    return {'schema_version':1,'route_id':manifest.route_id,'source_kind':manifest.source_kind,
            'matrix_source_kind':matrix.source_kind,'matrix_source_name':matrix.source_name,
            'capacity_only':capacity_only,'assumed_service_seconds':assumed_service_seconds,
            'results':{'greedy_append':greedy,'ortools':solver},'both_feasible':both,
            'drive_seconds_saved_vs_greedy':saved,
            'drive_saving_vs_greedy_pct':None if not both or greedy['total_drive_seconds']==0 else 100*saved/greedy['total_drive_seconds'],
            'scope':'Matched experimental static open-route fleet comparison. Greedy and OR-Tools are heuristics. No real fleet savings or optimality is implied; unavailable comparisons stay null.'}
