"""Reproducible Egyptian road-grounded synthetic delivery dataset.

All orders, packages, depot choices, driver sequences, traffic variation and
service labels are simulated. Public OSM geometry is real. These data are for
software development and controlled experiments, not operational validation.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import math
import shutil
import tempfile
from datetime import date,timedelta
from pathlib import Path

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra

from src.localization.schema import Depot,Stop,RouteManifest,TravelMatrix
from .road_graph import CAIRO_BBOX,extract_road_graph,load_graph,save_graph,NOMINAL

OSM_SOURCE='https://download.geofabrik.de/africa/egypt-261201.osm.pbf'
TFC_SOURCE='https://data.transportforcairo.com/data/cairo/public-transport-commercial-speeds/'
STUDY='https://doi.org/10.3390/vehicles8080174'


def _dump(path,data):
    path.write_text(json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(',',':'))+'\n',encoding='utf-8')


def _sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()


def transport_reference(path):
    import pandas as pd
    speeds=pd.read_parquet(path,columns=['speed'])['speed'].to_numpy(dtype=float)
    valid=speeds[np.isfinite(speeds)&(speeds>0)]
    if len(valid)==0:raise ValueError('No positive reference speeds.')
    return {'data_source':TFC_SOURCE,'license':'CC BY 4.0','sha256':_sha(path),'records':int(len(valid)),
            'median_kmh':float(np.median(valid)),'p10_kmh':float(np.quantile(valid,.1)),'p90_kmh':float(np.quantile(valid,.9)),
            'scope':'Public-transport commercial speed observations in 2021 morning peak; contextual benchmark only, not courier speeds or live traffic.'}


def _driver_order(matrix,rng):
    order=[0];remaining=set(range(1,len(matrix)))
    while remaining:
        choices=sorted(remaining,key=lambda k:(matrix[order[-1],k],k))[:3]
        next_=int(rng.choice(choices,p=np.array([.72,.2,.08][:len(choices)])/sum([.72,.2,.08][:len(choices)])))
        order.append(next_);remaining.remove(next_)
    return order


def generate_dataset(graph,output_dir,*,routes=160,min_stops=12,max_stops=25,seed=42,source_sha256=None,speed_reference=None,osm_source=OSM_SOURCE):
    if not isinstance(routes,int) or isinstance(routes,bool) or routes<16 or routes>5000:
        raise ValueError('routes must be 16–5000.')
    if not 2<=min_stops<=max_stops<=250:raise ValueError('Invalid route stop range.')
    dest=Path(output_dir).resolve()
    if dest.exists():raise FileExistsError(f'Output already exists: {dest}')
    dest.parent.mkdir(parents=True,exist_ok=True)
    rng=np.random.default_rng(seed)
    coords=np.asarray(graph['coords']);n=len(coords)
    rows=np.asarray(graph['rows']);cols=np.asarray(graph['cols']);base=np.asarray(graph['base_seconds'])
    if n<=max_stops or len(base)==0 or not np.isfinite(base).all() or (base<=0).any():raise ValueError('Road graph is too small or invalid.')
    eastscale=math.cos(math.radians(float(coords[:,0].mean())))
    xy=coords*np.array([111.,111.*eastscale])  # km approximation for sampling only
    base_graph=csr_matrix((base,(rows,cols)),shape=(n,n))
    # Simulated depot locations snapped to public road nodes, never company depots.
    mins=coords.min(0);maxs=coords.max(0)
    centers=[mins+(maxs-mins)*np.array(f) for f in [(.28,.25),(.27,.73),(.72,.27),(.7,.75)]]
    depots_idx=[int(np.argmin(np.sum((coords-c)**2,axis=1))) for c in centers]
    if len(set(depots_idx))!=4:raise ValueError('Road graph cannot support four distinct synthetic depots.')
    days=math.ceil(routes/4);train_end=int(days*.7);val_end=max(train_end+1,int(days*.85))
    if val_end>=days:raise ValueError('Need enough distinct dates for three temporal partitions.')
    tmp=Path(tempfile.mkdtemp(prefix='.synthetic-eg-',dir=dest.parent))
    source_name=f'OptiMile Egyptian simulation v1 seed={seed}'
    cases=[];road_cases=[];counts={'train':0,'val':0,'test':0};stops_total=packages_total=0
    try:
        for folder in ['manifests','matrices','road_baselines']:(tmp/folder).mkdir()
        with (tmp/'packages.jsonl').open('w',encoding='utf-8') as packages_file:
            for k in range(routes):
                day=k//4;date_=date(2025,1,1)+timedelta(days=day)
                split='train' if day<train_end else 'val' if day<val_end else 'test';counts[split]+=1
                hour=int(rng.choice([7,8,9,10,11,12,13,14,15,16,17,18],p=np.array([1,2,2,2,1,1,1,1,1,2,2,1])/17))
                minute=int(rng.integers(0,60));depot_slot=k%len(depots_idx);dep=depots_idx[depot_slot]
                nearby=np.flatnonzero((np.linalg.norm(xy-xy[dep],axis=1)<3.8)&(np.linalg.norm(xy-xy[dep],axis=1)>.12))
                if len(nearby)<max_stops:nearby=np.array([i for i in range(n) if i!=dep])
                m=int(rng.integers(min_stops,max_stops+1))
                centroid=int(rng.choice(nearby));dist=np.linalg.norm(xy[nearby]-xy[centroid],axis=1)
                weights=np.exp(-dist/1.0);weights/=weights.sum()
                chosen=[int(i) for i in rng.choice(nearby,size=m,replace=False,p=weights)]
                selected=[dep,*chosen]
                # Peak/off-peak variations are explicit synthetic assumptions; the
                # public transit speed sample is contextual and not used as a label.
                peak=hour in {7,8,9,16,17,18};weekend=date_.weekday() in {4,5}
                multiplier=rng.uniform(1.25,1.8) if peak else rng.uniform(1.02,1.35)
                if weekend:multiplier*=.88
                jam_center=xy[int(rng.choice(nearby))];edge_mid=(xy[rows]+xy[cols])/2
                local_jam=1+float(rng.uniform(.1,.6))*np.exp(-np.linalg.norm(edge_mid-jam_center,axis=1)/.8)
                variation=np.clip(rng.lognormal(0,.12,size=len(base)),.75,1.5)
                simulated=csr_matrix((base*multiplier*local_jam*variation,(rows,cols)),shape=(n,n))
                true=dijkstra(simulated,directed=True,indices=selected)[:,selected]
                static=dijkstra(base_graph,directed=True,indices=selected)[:,selected]
                if not np.isfinite(true).all() or not np.isfinite(static).all():raise RuntimeError('Unexpected unreachable nodes in strongly connected graph.')
                route_id=f'EGSIM_{k+1:05d}';depot=Depot(f'EGSIM_D{depot_slot+1}',float(coords[dep,0]),float(coords[dep,1]),'Cairo-simulation','DEPOT')
                stops=[];package_records=[]
                for i,node in enumerate(chosen,1):
                    stop_id=f'S{i:03d}';count=int(rng.choice([1,2,3,4],p=[.62,.24,.1,.04]));packages_total+=count
                    sizes=np.clip(rng.lognormal(np.log([25.,20.,12.]),.5,size=(count,3)),4,65);volumes=np.prod(sizes,axis=1)
                    # Parcel size/count-dependent hypothetical handling model.
                    planned=50+35*count+18*math.log1p(float(volumes.sum())/1000.)
                    simulated_service=max(25.,planned*(1.15 if peak else 1.)+float(rng.normal(20,25)))
                    has_window=bool(rng.random()<.3);start=float(rng.uniform(0,1.5)) if has_window else None;end=start+float(rng.uniform(1.5,3.5)) if has_window else None
                    zone=f'GRID_{int((coords[node,0]-coords[:,0].min())/.01):02d}_{int((coords[node,1]-coords[:,1].min())/.01):02d}'
                    stops.append(Stop(stop_id,float(coords[node,0]),float(coords[node,1]),packages=count,volume_cm3=float(volumes.sum()),max_pkg_volume_cm3=float(volumes.max()),zone_id=zone,has_time_window=has_window,tw_start_h=start,tw_end_h=end,planned_service_seconds=float(planned),observed_service_seconds=simulated_service))
                    for j,(dims,vol) in enumerate(zip(sizes,volumes),1):
                        package_records.append({'package_id':f'{route_id}_{stop_id}_P{j}','stop_id':stop_id,'dimensions_cm':{'length':float(dims[0]),'width':float(dims[1]),'height':float(dims[2])},'volume_cm3':float(vol)})
                order_indices=_driver_order(true,rng);node_ids=(depot.node_id,*(s.stop_id for s in stops))
                manifest=RouteManifest(route_id,depot,tuple(stops),'simulation',source_name,split=split,departure_date=date_.isoformat(),departure_time=f'{hour:02d}:{minute:02d}:00',departure_timezone='Africa/Cairo',driver_order=tuple(node_ids[j] for j in order_indices))
                sim_matrix=TravelMatrix(node_ids,true,'simulation','OSM graph + synthetic traffic factors; not measured')
                base_matrix=TravelMatrix(node_ids,static,'road_network_estimate','OSM geometry + assumed class speeds; no live traffic')
                mp=f'manifests/{route_id}.json';tp=f'matrices/{route_id}.json';rp=f'road_baselines/{route_id}.json'
                _dump(tmp/mp,manifest.to_dict());_dump(tmp/tp,sim_matrix.to_dict());_dump(tmp/rp,base_matrix.to_dict())
                packages_file.write(json.dumps({'source_kind':'simulation','route_id':route_id,'packages':package_records},allow_nan=False)+'\n')
                cases.append({'manifest':mp,'matrix':tp});road_cases.append({'manifest':mp,'matrix':rp,'reference_matrix':tp});stops_total+=m
                if (k+1)%20==0:print(f'Generated {k+1}/{routes} simulated routes',flush=True)
        _dump(tmp/'cases.json',cases);_dump(tmp/'road_reference_cases.json',road_cases)
        meta={'schema_version':1,'dataset_type':'SYNTHETIC — not actual Egyptian delivery orders','seed':seed,'route_count':routes,
              'stop_count':stops_total,'package_count':packages_total,'route_split_counts':counts,
              'osm_source':osm_source,'bbox_south_west_north_east':list(CAIRO_BBOX),'osm_pbf_sha256':source_sha256,'osm_license':'ODbL 1.0; © OpenStreetMap contributors, distribution via Geofabrik',
              'study_reference':STUDY,'public_transport_reference':speed_reference,'graph_nodes':int(n),'graph_directed_edges':int(len(rows)),
              'scope':'Bounded central Cairo public road network; depots and delivery stops sampled on road nodes. No addresses or company orders. Turn restrictions/access approximation; no real navigation guarantee.',
              'assumptions':{'nominal_road_class_kmh':NOMINAL,'traffic':'Peak 1.25–1.8, off-peak 1.02–1.35; synthetic local jam/noise; Fri/Sat factor .88','service':'Simulated from package count and volume, with noise; observed_service_seconds is simulated, NOT measured.','driver_order':'Synthetic stochastic nearest-three heuristic on simulated cost; NOT human-driver ground truth.','windows':'30% synthetic broad service-start windows, independent of actual arrivals; not assured feasible.','depots':'Four fictional depots snapped to road nodes; no relation to companies.','splits':'Chronological synthetic dates starting 2025-01-01; four routes per date, 70/15/15-day splits.','package_dimensions':'Clipped lognormal fictional dimensions; not measured customer packages.'}}
        _dump(tmp/'metadata.json',meta)
        (tmp/'README.txt').write_text('SYNTHETIC data generated for OptiMile experiments. NOT actual courier records.\nPublic map data © OpenStreetMap contributors (ODbL 1.0), extract from Geofabrik.\nhttps://www.openstreetmap.org/copyright\nSee metadata.json for sources and all assumptions. Preserve attribution.\n',encoding='utf-8')
        if dest.exists():raise FileExistsError(str(dest))
        tmp.rename(dest);return meta
    except BaseException:shutil.rmtree(tmp,ignore_errors=True);raise


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--pbf',required=True);p.add_argument('--osm-source',default=OSM_SOURCE);p.add_argument('--graph-cache');p.add_argument('--transport-speeds');p.add_argument('--output-dir',required=True);p.add_argument('--routes',type=int,default=160);p.add_argument('--min-stops',type=int,default=12);p.add_argument('--max-stops',type=int,default=25);p.add_argument('--seed',type=int,default=42);a=p.parse_args()
    # The cache is local to a specific map extraction; validate fingerprint on reuse.
    source_sha=_sha(a.pbf)
    if a.graph_cache and Path(a.graph_cache).exists():
        cache=load_graph(a.graph_cache)
        if str(cache.get('pbf_sha256',''))!=source_sha:raise ValueError('Graph cache does not match PBF fingerprint.')
    else:
        cache=extract_road_graph(a.pbf);cache['pbf_sha256']=np.array(source_sha)
        if a.graph_cache:save_graph(cache,a.graph_cache)
    ref=transport_reference(a.transport_speeds) if a.transport_speeds else None
    meta=generate_dataset(cache,a.output_dir,routes=a.routes,min_stops=a.min_stops,max_stops=a.max_stops,seed=a.seed,source_sha256=source_sha,speed_reference=ref,osm_source=a.osm_source)
    print(json.dumps(meta,indent=2,ensure_ascii=False))

if __name__=='__main__':main()
