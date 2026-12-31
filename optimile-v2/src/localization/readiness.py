"""Audit route cases and identify what can actually be evaluated or trained.

This report checks structurally available labels and inputs, not data rights,
measurement authenticity, or model performance. No features or models are fit.
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path

from .schema import RouteManifest, TravelMatrix
from .staging import _sparse_edge_rows


def audit_cases(index_path):
    index=Path(index_path).resolve()
    cases=json.loads(index.read_text(encoding='utf-8'))
    if not isinstance(cases,list) or not cases:
        raise ValueError('Case index must be a nonempty JSON array.')
    cohort_counts=defaultdict(Counter)
    date_ranges=defaultdict(lambda: defaultdict(list))
    duplicate_ids=[]
    errors=[]
    seen=set()
    for i,case in enumerate(cases,1):
        try:
            if (not isinstance(case,dict) or 'manifest' not in case or
                set(case)-{'manifest','matrix','legs','reference_matrix'} or
                ('matrix' in case and 'legs' in case) or ('reference_matrix' in case and 'matrix' not in case)):
                raise ValueError('Case requires manifest and optional matrix OR sparse legs; reference requires matrix.')
            if any(not isinstance(path,str) or not path for path in case.values()):
                raise ValueError('Case paths must be nonempty strings.')
            route=RouteManifest.from_dict(json.loads((index.parent/case['manifest']).read_text(encoding='utf-8')))
            identity=route.source_kind,route.source_name,route.route_id
            if identity in seen:
                duplicate_ids.append({'case_number':i,'source_kind':identity[0],'source_name':identity[1],'route_id':identity[2]})
                continue
            seen.add(identity)
            route_cohort=route.source_kind,route.source_name,route.depot.region
            local=Counter()
            local['routes']=1
            local['stops']=len(route.stops)
            local['routes_with_driver_order']=int(route.driver_order is not None)
            local['routes_with_known_departure_date']=int(route.departure_date is not None)
            local['routes_with_known_departure_timezone']=int(route.departure_timezone is not None)
            packages=all(all(v is not None for v in (s.packages,s.volume_cm3,s.max_pkg_volume_cm3)) for s in route.stops)
            windows=all(s.has_time_window is False or (s.has_time_window is True and s.tw_start_h is not None) for s in route.stops)
            planned=all(s.planned_service_seconds is not None for s in route.stops)
            local['stops_with_planned_service']=sum(s.planned_service_seconds is not None for s in route.stops)
            local['stops_with_observed_service']=sum(s.observed_service_seconds is not None for s in route.stops)
            local['routes_with_complete_package_features']=int(packages)
            local['routes_with_complete_window_status_or_bounds']=int(windows)
            local['routes_with_complete_planned_service']=int(planned)
            possible=len(route.node_ids)*(len(route.node_ids)-1)
            local['possible_directed_edges']=possible
            if 'matrix' in case:
                matrix=TravelMatrix.from_dict(json.loads((index.parent/case['matrix']).read_text(encoding='utf-8'))).aligned(route.node_ids)
                local['routes_with_complete_matrix']=1
                local['routes_ready_for_classical_routing']=1
                local['routes_with_structural_ppo_inputs']=int(packages)
                local['routes_with_window_solver_inputs']=int(windows and planned)
                local[f'directed_edges_{matrix.source_kind}']=possible
                if 'reference_matrix' in case:
                    reference=TravelMatrix.from_dict(json.loads((index.parent/case['reference_matrix']).read_text(encoding='utf-8'))).aligned(route.node_ids)
                    local[f'routes_with_reference_{reference.source_kind}']=1
                if matrix.source_kind=='observed':
                    local['observed_travel_target_edges']=possible
            elif 'legs' in case:
                count=0
                for _,_,_,kind,_ in _sparse_edge_rows(route,index.parent/case['legs']):
                    local[f'directed_edges_{kind}']+=1
                    local['observed_travel_target_edges']+=kind=='observed'
                    count+=1
                local['routes_with_sparse_leg_file']=1
                local['sparse_edges']=count
            # Training readiness excludes toy fixtures and unlabeled/evaluation splits.
            if route.source_kind!='fixture' and route.split in {'train','val','test'}:
                local['training_stage_observed_travel_targets']=local['observed_travel_target_edges']
                local['training_stage_observed_service_targets']=local['stops_with_observed_service']
                local['training_stage_planned_service_targets']=local['stops_with_planned_service']
            cohort_counts[(*route_cohort,route.split)].update(local)
            if route.departure_date is not None:
                date_ranges[route_cohort][route.split].append(route.departure_date)
        except (ValueError,TypeError,KeyError,OSError,RuntimeError) as exc:
            errors.append({'case_number':i,'error':str(exc)})
    cohorts=[]
    for key,counts in sorted(cohort_counts.items()):
        cohorts.append(dict(zip(('source_kind','source_name','region','split'),key)) | {'counts':dict(counts)})
    temporal=[]
    for key,splits in sorted(date_ranges.items()):
        spans={split:{'first':min(days),'last':max(days)} for split,days in sorted(splits.items())}
        for earlier,later in [('train','val'),('train','test'),('val','test')]:
            if earlier in spans and later in spans and spans[earlier]['last']>=spans[later]['first']:
                temporal.append(dict(zip(('source_kind','source_name','region'),key)) | {'earlier':earlier,'later':later,
                                          'earlier_last_date':spans[earlier]['last'],'later_first_date':spans[later]['first']})
    return {'schema_version':1,'case_count':len(cases),'valid_unique_case_count':sum(c['counts']['routes'] for c in cohorts),
            'invalid_cases':errors,'duplicates':duplicate_ids,'temporal_overlap_flags':temporal,'cohorts':cohorts,
            'note':'Structural readiness only. An explicit observed label is not proof of authenticity; PPO structural inputs are not proof of domain compatibility. Estimated matrices are counted separately. Temporal flags identify overlapping dates, not necessarily actual leakage under non-temporal split designs.'}
