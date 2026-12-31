"""Prepare a benchmark case bundle from normalized manifests and local OSRM.

This is a research conversion, not collection of observed courier timings.
Only explicit inputs are processed; the number of routes is mandatory.
"""
from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

from .road_network import build_osrm_matrix
from .schema import RouteManifest


def export_road_cases(cases_path, output_dir, *, max_routes, source_name,
                      endpoint='http://127.0.0.1:5000', block_size=40, timeout=30.0, fetch=None):
    if isinstance(max_routes,bool) or not isinstance(max_routes,int) or max_routes <= 0:
        raise ValueError('max_routes must be a positive integer.')
    index=Path(cases_path).resolve()
    dest=Path(output_dir).resolve()
    if dest.exists():
        raise FileExistsError(f'Output already exists: {dest}')
    cases=json.loads(index.read_text(encoding='utf-8'))
    if not isinstance(cases,list) or not cases:
        raise ValueError('Case index must be a nonempty array.')
    if any(not isinstance(c,dict) or set(c)!={'manifest'} or not isinstance(c['manifest'],str) for c in cases):
        raise ValueError('Input cases must contain only manifest paths; existing matrices are not replaced.')
    def dump(path,data):
        path.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    dest.parent.mkdir(parents=True,exist_ok=True)
    temp=Path(tempfile.mkdtemp(prefix='.optimile-road-',dir=dest.parent))
    seen=set()
    result=[]
    try:
        (temp/'manifests').mkdir()
        (temp/'matrices').mkdir()
        for i,case in enumerate(cases[:max_routes],1):
            manifest=RouteManifest.from_dict(json.loads((index.parent/case['manifest']).read_text(encoding='utf-8')))
            identity=manifest.source_kind,manifest.source_name,manifest.route_id
            if identity in seen:
                raise ValueError(f'Duplicate route identity: {identity}')
            seen.add(identity)
            matrix=build_osrm_matrix(manifest,source_name=source_name,endpoint=endpoint,
                                     block_size=block_size,timeout=timeout,fetch=fetch)
            mp=f'manifests/route-{i:08d}.json'
            tp=f'matrices/route-{i:08d}.json'
            dump(temp/mp,manifest.to_dict());dump(temp/tp,matrix.to_dict())
            result.append({'manifest':mp,'matrix':tp})
        summary={'input_route_count':len(cases),'processed_route_count':len(result),'unprocessed_route_count':len(cases)-len(result),
                 'matrix_source_kind':'road_network_estimate','matrix_source_name':source_name,
                 'note':'Estimates from a local road network, not observed driving times or live traffic.'}
        dump(temp/'cases.json',result);dump(temp/'summary.json',summary)
        if dest.exists():
            raise FileExistsError(f'Output already exists: {dest}')
        temp.rename(dest)
        return summary
    except BaseException:
        shutil.rmtree(temp,ignore_errors=True)
        raise
