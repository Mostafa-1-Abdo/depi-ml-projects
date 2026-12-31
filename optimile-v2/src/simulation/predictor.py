"""V2 simulation-trained inference pipeline; independent from V1 serving.

Only load locally trusted model artifacts you trained or obtained from the
owner's authorized workspace. Never load arbitrary uploaded pickle files.
"""
from __future__ import annotations
from dataclasses import replace
from functools import lru_cache
from pathlib import Path
import json

import joblib
import numpy as np

from src.localization.schema import RouteManifest,TravelMatrix
from src.routing.benchmark import benchmark_route
from src.routing.fleet import solve_fleet
from src.routing.schedule import evaluate_schedule
from src.routing.time_windows import solve_time_windows
from .features import TIER1_FEATURES,TIER2_FEATURES,tier1_features,tier2_features


def load_artifact(path,tier):
    # Path and artifacts are controlled by the local operator, never UI uploads.
    payload=joblib.load(path)
    expected=TIER1_FEATURES if tier=='tier1' else TIER2_FEATURES
    if not isinstance(payload,dict) or payload.get('tier')!=tier or payload.get('source_kind')!='simulation' or payload.get('feature_cols')!=expected or 'model' not in payload:
        raise ValueError(f'Invalid or incompatible V2 {tier} artifact.')
    return payload


@lru_cache(maxsize=8)
def _cached_artifact(path,tier,mtime,size):
    return load_artifact(path,tier)


def _artifact(root,tier):
    p=(Path(root)/tier/'best_model.joblib').resolve();stat=p.stat()
    return _cached_artifact(str(p),tier,stat.st_mtime_ns,stat.st_size)


def predict_travel_matrix(manifest,road_matrix,payload):
    x,i,j=tier1_features(manifest,road_matrix);pred=np.asarray(payload['model'].predict(x),dtype=float)
    if pred.shape!=(len(x),) or not np.isfinite(pred).all():raise ValueError('Tier 1 produced invalid predictions.')
    n=len(manifest.node_ids);values=np.zeros((n,n));values[i,j]=np.maximum(1e-3,pred)
    return TravelMatrix(manifest.node_ids,values,'model_prediction','OptiMile V2 simulation-trained '+payload['model_name'])


def predict_service(manifest,payload):
    x=tier2_features(manifest);pred=np.asarray(payload['model'].predict(x),dtype=float)
    if pred.shape!=(len(x),) or not np.isfinite(pred).all():raise ValueError('Tier 2 produced invalid predictions.')
    # Use predictions as planning duration, never overwrite original input records.
    return replace(manifest,stops=tuple(replace(s,planned_service_seconds=float(max(0.,p)),observed_service_seconds=None) for s,p in zip(manifest.stops,pred)))


def load_strategy(artifact_root):
    path=Path(artifact_root)/'tier3'/'best_strategy.json'
    data=json.loads(path.read_text(encoding='utf-8'))
    if data.get('source_kind')!='simulation' or data.get('selected_method') not in {'nearest_neighbor','nn_local_search','ortools','ppo'}:
        raise ValueError('Invalid V2 strategy artifact.')
    return data


def predict_route(manifest:RouteManifest,road_matrix:TravelMatrix,artifact_root,*,enforce_windows=False,vehicles=None,strategy_override=None,traffic_delta=None,prior_sequences=None,blocked_arcs=None):
    t1=_artifact(artifact_root,'tier1');t2=_artifact(artifact_root,'tier2');strategy=load_strategy(artifact_root)
    predicted=predict_travel_matrix(manifest,road_matrix,t1);planned=predict_service(manifest,t2)
    if traffic_delta is not None:
        delta=np.asarray(traffic_delta,dtype=float)
        if delta.shape!=predicted.values.shape or not np.isfinite(delta).all() or np.any(delta<0) or np.any(delta.diagonal()!=0):
            raise ValueError('Invalid road traffic time delta.')
        predicted=TravelMatrix(manifest.node_ids,predicted.values+delta,'model_prediction',
                               'Simulation-trained travel estimate plus traffic snapshot delay')
    method=strategy['selected_method'] if strategy_override is None else strategy_override
    if method not in {'nearest_neighbor','nn_local_search','ortools','ppo'}:raise ValueError('Unsupported V2 routing strategy.')
    ppo_path=Path(artifact_root)/'tier3'
    if method=='ppo' and not (ppo_path/'tier3_config.json').exists():ppo_path=ppo_path/'ppo_candidate'
    if vehicles is not None:
        result=solve_fleet(planned,predicted,vehicles,capacity_only=not enforce_windows,time_limit_seconds=2,blocked_arcs=blocked_arcs)
        # Capacity-only optimization does not enforce windows. Independently
        # diagnose ETA/late stops for each assigned open route for dispatch UI.
        if result['status']=='feasible' and not enforce_windows:
            lookup={node:i for i,node in enumerate(planned.node_ids)}
            stop_by_id={stop.stop_id:stop for stop in planned.stops}
            for vehicle in result['vehicle_routes']:
                if not vehicle['used']:continue
                order=vehicle['sequence'];indices=[lookup[node] for node in order]
                subset=replace(planned,stops=tuple(stop_by_id[node] for node in order[1:]),driver_order=None)
                matrix=TravelMatrix(tuple(order),predicted.values[np.ix_(indices,indices)],predicted.source_kind,predicted.source_name)
                vehicle['diagnostic_schedule']=evaluate_schedule(subset,matrix,order)
        mode='fleet_ortools'
    elif blocked_arcs is not None and np.any(blocked_arcs):
        raise ValueError('Road availability restrictions require fleet routing.')
    elif enforce_windows:
        result=solve_time_windows(planned,predicted,time_limit_seconds=2);mode='single_ortools_windows'
    else:
        report=benchmark_route(planned,predicted,methods=[method],artifacts_dir=ppo_path if method=='ppo' else None,ortools_seconds=1)
        row=report['results'][0];result={'status':'feasible','sequence':row['sequence'],'drive_seconds':row['objective_drive_seconds'],
                                         'schedule':evaluate_schedule(planned,predicted,row['sequence'])};mode=method
    if prior_sequences and result['status']=='feasible':
        result=stabilize_plan(planned,predicted,result,vehicles,enforce_windows,prior_sequences,blocked_arcs)
    return {'schema_version':1,'source_kind':'simulation-trained','route_id':manifest.route_id,'tier1_model':t1['model_name'],
            'tier2_model':t2['model_name'],'tier3_method':mode,'status':result['status'],'plan':result,
            'predicted_matrix':predicted.to_dict(),'predicted_service_seconds':{s.stop_id:s.planned_service_seconds for s in planned.stops},
            'scope':'V2 simulation-trained model predictions; no actual Egyptian operational validation. Do not deploy without independent real-data evaluation.'}


def stabilize_plan(manifest, matrix, optimized, vehicles, enforce_windows, prior_sequences, blocked_arcs=None):
    """Preserve valid existing assignments/orders when refreshed traffic gives
    no material reason to change them. Always recompute schedules and costs."""
    import math
    matrix=matrix.aligned(manifest.node_ids)
    depot=manifest.depot.node_id
    expected={s.stop_id for s in manifest.stops}
    lookup={n:i for i,n in enumerate(manifest.node_ids)}
    stop_by_id={s.stop_id:s for s in manifest.stops}
    if not isinstance(prior_sequences,dict):
        return optimized
    labels=[v['vehicle_id'] for v in vehicles] if vehicles is not None else ['Vehicle 1']
    if set(prior_sequences)-set(labels):
        return optimized
    seen=[]
    for sequence in prior_sequences.values():
        if not isinstance(sequence,list) or not sequence or sequence[0]!=depot:
            return optimized
        seen.extend(sequence[1:])
    if len(seen)!=len(expected) or set(seen)!=expected:
        return optimized
    if blocked_arcs is not None and any(blocked_arcs[lookup[a],lookup[b]]
            for seq in prior_sequences.values() for a,b in zip(seq,seq[1:])):
        return optimized
    if vehicles is None:
        sequence=prior_sequences.get('Vehicle 1')
        if not sequence:
            return optimized
        sc=evaluate_schedule(manifest,matrix,sequence)
        if enforce_windows and sc['window_feasible'] is not True:
            return optimized
        fixed=sc['drive_seconds']
        if fixed-optimized['drive_seconds'] < max(30.,.02*fixed):
            return {**optimized,'sequence':sequence,'drive_seconds':fixed,'schedule':sc}
        return optimized
    prior=[]
    for v in vehicles:
        label=v['vehicle_id']
        seq=prior_sequences.get(label,[depot])
        cap=float(v['capacity_cm3'])
        volume=math.fsum(stop_by_id[s].volume_cm3 or 0 for s in seq[1:])
        if sum(math.ceil(stop_by_id[s].volume_cm3 or 0) for s in seq[1:])>math.floor(cap):
            return optimized
        drive=math.fsum(float(matrix.values[lookup[a],lookup[b]]) for a,b in zip(seq,seq[1:]))
        schedule=None
        if len(seq)>1:
            sub=replace(manifest,stops=tuple(stop_by_id[n] for n in seq[1:]),driver_order=None)
            ids=[lookup[n] for n in seq]
            costs=TravelMatrix(tuple(seq),matrix.values[np.ix_(ids,ids)],matrix.source_kind,matrix.source_name)
            schedule=evaluate_schedule(sub,costs,seq)
            if enforce_windows and schedule['window_feasible'] is not True:
                return optimized
        entry={'vehicle_id':label,'used':len(seq)>1,'sequence':seq,'delivery_stops':len(seq)-1,
               'volume_cm3':volume,'capacity_cm3':cap,'capacity_utilization_pct':100*volume/cap,
               'drive_seconds':drive,'schedule':schedule if enforce_windows else None}
        if not enforce_windows and schedule:
            entry['diagnostic_schedule']=schedule
        prior.append(entry)
    fixed=math.fsum(x['drive_seconds'] for x in prior)
    if fixed-optimized['total_drive_seconds'] < max(30.,.02*fixed):
        return {**optimized,'vehicle_routes':prior,'total_drive_seconds':fixed,
                'used_vehicle_count':sum(x['used'] for x in prior)}
    return optimized
