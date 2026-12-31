"""Extract a bounded directed OSM road graph for a research simulation.

This approximates passenger-car access/speed, not a legal navigation engine:
turn restrictions, conditional access and live traffic are not modeled.
"""
from __future__ import annotations
import math
import re
from pathlib import Path

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components

# Modeling assumptions, km/h before synthetic congestion. Not measured speeds.
NOMINAL = {'motorway':70.,'trunk':60.,'primary':45.,'secondary':35.,'tertiary':30.,
           'residential':22.,'unclassified':25.,'living_street':12.,'service':15.,
           'motorway_link':35.,'trunk_link':35.,'primary_link':30.,'secondary_link':25.,'tertiary_link':20.}
CAIRO_BBOX=(30.02,31.20,30.105,31.31)  # bounded research window, not all Greater Cairo


def haversine_m(a,b):
    lat1,lon1,lat2,lon2=map(math.radians,(*a,*b))
    h=math.sin((lat2-lat1)/2)**2+math.cos(lat1)*math.cos(lat2)*math.sin((lon2-lon1)/2)**2
    return 6_371_000*2*math.asin(min(1.,math.sqrt(h)))


def speed_kmh(kind,raw):
    assumed=NOMINAL[kind]
    if raw:
        text=str(raw).strip().lower()
        m=re.fullmatch(r'(\d+(?:\.\d+)?)\s*(km/h|kph|mph)?',text)
        if m:
            val=float(m.group(1))*(1.609344 if m.group(2)=='mph' else 1.)
            if 5<=val<=150: return min(assumed,val)
    return assumed


def extract_road_graph(pbf_path, bbox=CAIRO_BBOX):
    import osmium
    south,west,north,east=map(float,bbox)
    if not -90<=south<north<=90 or not -180<=west<east<=180:
        raise ValueError('Invalid bounding box.')
    class Handler(osmium.SimpleHandler):
        def __init__(self):
            super().__init__();self.nodes={};self.edges={};self.allowed=0
        def node(self,n):
            if n.location.valid():
                lat,lon=n.location.lat,n.location.lon
                if south<=lat<=north and west<=lon<=east:self.nodes[n.id]=(lat,lon)
        def way(self,w):
            kind=w.tags.get('highway')
            if kind not in NOMINAL:return
            access=w.tags.get('motor_vehicle') or w.tags.get('vehicle') or w.tags.get('access')
            if access in {'no','private','agricultural','forestry','emergency','customers'}:return
            direction=w.tags.get('oneway')
            if direction in {'reversible','alternating'}:return
            forward=direction!='-1'
            backward=(direction in {'-1','no','false','0'} or
                      (direction not in {'yes','true','1'} and w.tags.get('junction') not in {'roundabout','circular'} and kind not in {'motorway','motorway_link'}))
            speed=speed_kmh(kind,w.tags.get('maxspeed'))
            refs=[n.ref for n in w.nodes]
            for a,b in zip(refs,refs[1:]):
                if a==b or a not in self.nodes or b not in self.nodes:continue
                length=haversine_m(self.nodes[a],self.nodes[b])
                if not math.isfinite(length) or length<=.01:continue
                sec=length/(speed/3.6)
                for pair,allow in (((a,b),forward),((b,a),backward)):
                    if allow and (pair not in self.edges or sec<self.edges[pair][0]):self.edges[pair]=(sec,length)
    h=Handler();h.apply_file(str(pbf_path),locations=False)
    if not h.edges:raise ValueError('No usable directed roads found in the selected bounding box.')
    ids=sorted({i for edge in h.edges for i in edge});lookup={node:i for i,node in enumerate(ids)}
    rows=np.array([lookup[a] for a,b in h.edges],dtype=np.int32);cols=np.array([lookup[b] for a,b in h.edges],dtype=np.int32)
    secs=np.array([v[0] for v in h.edges.values()]);lengths=np.array([v[1] for v in h.edges.values()])
    coords=np.array([h.nodes[i] for i in ids]);g=csr_matrix((secs,(rows,cols)),shape=(len(ids),len(ids)))
    _,labels=connected_components(g,directed=True,connection='strong');component=int(np.argmax(np.bincount(labels)))
    keep=np.flatnonzero(labels==component)
    if len(keep)<20:raise ValueError('Largest strongly connected component too small.')
    remap=np.full(len(ids),-1,dtype=np.int32);remap[keep]=np.arange(len(keep),dtype=np.int32)
    mask=(remap[rows]>=0)&(remap[cols]>=0)
    return {'coords':coords[keep],'rows':remap[rows[mask]],'cols':remap[cols[mask]],'base_seconds':secs[mask],
            'length_m':lengths[mask],'osm_node_ids':np.array(ids,dtype=np.int64)[keep],
            'all_road_nodes':len(ids),'all_directed_edges':len(rows)}


def save_graph(graph,path):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('xb') as f:np.savez_compressed(f,**graph)


def load_graph(path):
    with np.load(path,allow_pickle=False) as f:return {k:f[k] for k in f.files}
