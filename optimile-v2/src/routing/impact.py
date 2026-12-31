"""Translate matched benchmark drive-time differences into explicit cost scenarios.

Rates are user-supplied assumptions, not market prices. No fuel-distance,
service, overtime, profit or realized savings assumptions are silently included.
"""
from __future__ import annotations

import math
from collections import defaultdict
from statistics import fmean

from src.localization.schema import finite, identifier


def estimate_impact(reports, *, baseline_method, candidate_method,
                    currency, avoidable_cost_per_drive_hour, runs_per_period=None,
                    scoring='auto'):
    """Compare matching methods on the same reference (when available) or objective.

    Each cohort stays separate by data, split, matrix provenance and scoring
    basis. Optional extrapolation uses the mean of this exact cohort and assumes
    its routes are representative; no extrapolation occurs by default.
    """
    baseline=identifier(baseline_method,'baseline_method')
    candidate=identifier(candidate_method,'candidate_method')
    currency=identifier(currency,'currency').upper()
    if baseline==candidate:
        raise ValueError('Choose distinct baseline and candidate methods.')
    if len(currency)!=3 or not currency.isascii() or not currency.isalpha():
        raise ValueError('currency must be a three-letter currency code, such as EGP.')
    rate=finite(avoidable_cost_per_drive_hour,'avoidable_cost_per_drive_hour',minimum=0)
    if runs_per_period is not None and (isinstance(runs_per_period,bool) or not isinstance(runs_per_period,int) or runs_per_period<=0):
        raise ValueError('runs_per_period must be a positive integer.')
    if scoring not in {'auto','objective','reference'}:
        raise ValueError('scoring must be auto, objective or reference.')
    reports=tuple(reports)
    if not reports:
        raise ValueError('At least one benchmark route report is required.')
    groups=defaultdict(list)
    seen=set()
    for report in reports:
        if not isinstance(report,dict) or report.get('schema_version')!=1:
            raise ValueError('Expected schema_version=1 route benchmark reports.')
        identity=(report['source_kind'],report['source_name'],report['route_id'])
        if identity in seen:
            raise ValueError(f'Duplicate benchmark route: {identity}')
        seen.add(identity)
        rows=report['results']
        methods={row['method']:row for row in rows}
        if len(methods)!=len(rows) or not {baseline,candidate}<=set(methods):
            raise ValueError(f'Route {report["route_id"]} lacks unique results for both selected methods.')
        reference=report.get('reference_matrix')
        basis='reference' if scoring=='reference' or (scoring=='auto' and reference is not None) else 'objective'
        provenance=reference if basis=='reference' else report['objective_matrix']
        if provenance is None:
            raise ValueError(f'Route {report["route_id"]} has no reference matrix.')
        field=f'{basis}_drive_seconds'
        a=finite(methods[baseline].get(field),'baseline drive seconds',minimum=0)
        b=finite(methods[candidate].get(field),'candidate drive seconds',minimum=0)
        delta=a-b
        scenario=delta/3600*rate
        if not math.isfinite(scenario):
            raise ValueError('Scenario value exceeds numerical range.')
        objective=report['objective_matrix']
        key=(*identity[:2],report['dataset_split'],basis,objective['source_kind'],objective['source_name'],
             provenance['source_kind'],provenance['source_name'])
        groups[key].append({'route_id':identity[2],'baseline_drive_seconds':a,'candidate_drive_seconds':b,
                            'drive_seconds_saved':delta,'scenario_value':scenario})
    # Avoid erroneously multiplying a full-fleet count into each cohort.
    if runs_per_period is not None and len(groups)!=1:
        raise ValueError('Extrapolation requires exactly one cohort; select its reports first.')
    keys=('source_kind','source_name','dataset_split','score_basis','objective_source_kind','objective_source_name',
          'scoring_matrix_source_kind','scoring_matrix_source_name')
    cohorts=[]
    for key, rows in groups.items():
        baseline_total=math.fsum(r['baseline_drive_seconds'] for r in rows)
        candidate_total=math.fsum(r['candidate_drive_seconds'] for r in rows)
        saved=baseline_total-candidate_total
        average=fmean(r['scenario_value'] for r in rows)
        extrapolated=None if runs_per_period is None else average*runs_per_period
        if extrapolated is not None and not math.isfinite(extrapolated):
            raise ValueError('Extrapolated scenario exceeds numerical range.')
        cohorts.append({**dict(zip(keys,key)), 'route_count':len(rows), 'baseline_drive_seconds':baseline_total,
                        'candidate_drive_seconds':candidate_total,'drive_seconds_saved':saved,
                        'drive_time_saving_pct':None if baseline_total==0 else saved/baseline_total*100,
                        'improved_route_count':sum(r['drive_seconds_saved']>0 for r in rows),
                        'worse_route_count':sum(r['drive_seconds_saved']<0 for r in rows),
                        'sample_scenario_value':math.fsum(r['scenario_value'] for r in rows),
                        'mean_scenario_value_per_route':average, 'assumed_runs_per_period':runs_per_period,
                        'extrapolated_scenario_value_per_period':extrapolated,'routes':rows})
    return {'schema_version':1,'baseline_method':baseline,'candidate_method':candidate,'currency':currency,
            'assumed_avoidable_cost_per_drive_hour':rate,'cohorts':cohorts,
            'scope':'Scenario only: matrix-based driving time differences × a user-supplied avoidable hourly cost. Not observed realized savings, fuel or profit. Negative values mean estimated additional cost. No extrapolation validates representativeness.'}
