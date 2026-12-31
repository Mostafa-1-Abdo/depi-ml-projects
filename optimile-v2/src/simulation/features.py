"""Leak-resistant feature contracts for V2 synthetic experiments and inference."""
from __future__ import annotations
import json
from datetime import date,time
from pathlib import Path

import numpy as np
import pandas as pd
from src.localization.schema import RouteManifest,TravelMatrix

TIER1_FEATURES=['from_lat','from_lng','to_lat','to_lng','delta_lat','delta_lng','haversine_km','static_road_seconds','peak_road_seconds','weekend_road_seconds','from_depot','to_depot','same_zone','hour_sin','hour_cos','day_sin','day_cos','weekend','peak_hour']
TIER2_FEATURES=['lat','lng','packages','volume_cm3','log_volume_cm3','max_pkg_volume_cm3','has_time_window','hour_sin','hour_cos','day_sin','day_cos','weekend','peak_hour']


def temporal(manifest):
    if manifest.departure_date is None or manifest.departure_time is None:
        raise ValueError('V2 pilot requires departure date and time.')
    t=time.fromisoformat(manifest.departure_time);h=t.hour+t.minute/60;d=date.fromisoformat(manifest.departure_date).weekday()
    return {'hour_sin':np.sin(h*2*np.pi/24),'hour_cos':np.cos(h*2*np.pi/24),
            'day_sin':np.sin(d*2*np.pi/7),'day_cos':np.cos(d*2*np.pi/7),'weekend':int(d in {4,5}),'peak_hour':int(t.hour in {7,8,9,16,17,18})}


def tier1_features(manifest,base_matrix):
    base_matrix=base_matrix.aligned(manifest.node_ids)
    if base_matrix.source_kind!='road_network_estimate':raise ValueError('Tier 1 V2 requires a network estimate independent of the target.')
    nodes=(manifest.depot,*manifest.stops);lat=np.array([x.lat for x in nodes]);lng=np.array([x.lng for x in nodes]);n=len(nodes)
    i,j=np.where(~np.eye(n,dtype=bool));a,b=np.radians(lat[i]),np.radians(lat[j]);dl=np.radians(lng[j]-lng[i]);dp=b-a
    q=np.sin(dp/2)**2+np.cos(a)*np.cos(b)*np.sin(dl/2)**2
    zones=[None,*(s.zone_id for s in manifest.stops)];same=np.array([zones[x] is not None and zones[x]==zones[y] for x,y in zip(i,j)])
    values={'from_lat':lat[i],'from_lng':lng[i],'to_lat':lat[j],'to_lng':lng[j],
            'delta_lat':lat[j]-lat[i],'delta_lng':lng[j]-lng[i],'haversine_km':6371*2*np.arcsin(np.sqrt(np.clip(q,0,1))),
            'static_road_seconds':base_matrix.values[i,j],'peak_road_seconds':base_matrix.values[i,j]*temporal(manifest)['peak_hour'],'weekend_road_seconds':base_matrix.values[i,j]*temporal(manifest)['weekend'],'from_depot':i==0,'to_depot':j==0,'same_zone':same,**temporal(manifest)}
    return pd.DataFrame(values,columns=TIER1_FEATURES).astype('float32'),i,j


def tier2_features(manifest):
    # Neither planned nor observed service labels are part of the training input.
    values=[];t=temporal(manifest)
    for s in manifest.stops:
        if any(x is None for x in (s.packages,s.volume_cm3,s.max_pkg_volume_cm3,s.has_time_window)):
            raise ValueError(f'V2 service prediction requires package/window features at {s.stop_id}.')
        values.append({'lat':s.lat,'lng':s.lng,'packages':s.packages,'volume_cm3':s.volume_cm3,
                       'log_volume_cm3':np.log1p(s.volume_cm3),'max_pkg_volume_cm3':s.max_pkg_volume_cm3,'has_time_window':int(s.has_time_window),**t})
    return pd.DataFrame(values,columns=TIER2_FEATURES).astype('float32')


def read_cases(dataset_dir):
    root=Path(dataset_dir);meta=json.loads((root/'metadata.json').read_text());confidence=meta.get('dataset_type','')
    if not confidence.startswith('SYNTHETIC'):raise ValueError('This experiment expects explicitly synthetic data only.')
    seen=set();dates={x:set() for x in ('train','val','test')}
    cases=json.loads((root/'road_reference_cases.json').read_text());loaded=[]
    for item in cases:
        manifest=RouteManifest.from_dict(json.loads((root/item['manifest']).read_text()))
        if manifest.source_kind!='simulation' or manifest.split not in dates or manifest.route_id in seen:raise ValueError('Invalid or duplicated synthetic route identity/split.')
        seen.add(manifest.route_id);dates[manifest.split].add(date.fromisoformat(manifest.departure_date))
        base=TravelMatrix.from_dict(json.loads((root/item['matrix']).read_text())).aligned(manifest.node_ids)
        target=TravelMatrix.from_dict(json.loads((root/item['reference_matrix']).read_text())).aligned(manifest.node_ids)
        if base.source_kind!='road_network_estimate' or target.source_kind!='simulation':raise ValueError('Unexpected source provenance.')
        loaded.append((manifest,base,target))
    if not all(dates.values()) or max(dates['train'])>=min(dates['val']) or max(dates['val'])>=min(dates['test']):raise ValueError('Temporal split leakage or missing partition.')
    return meta,loaded
