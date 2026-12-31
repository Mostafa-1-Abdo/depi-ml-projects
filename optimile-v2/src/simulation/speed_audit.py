"""Contextual comparison of synthetic speed proxies with public transit speeds.

Shortest-network distance divided by simulated travel time is not observed
vehicle speed. Transit commercial speeds are not courier telemetry.
"""
import argparse,json
from pathlib import Path
import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra
from scipy.spatial import cKDTree
from .features import read_cases
from .road_graph import load_graph

def run(dataset,graph_path,partition='test'):
    meta,cases=read_cases(dataset);graph=load_graph(graph_path);coords=graph['coords']
    distance_graph=csr_matrix((graph['length_m'],(graph['rows'],graph['cols'])),shape=(len(coords),len(coords)))
    tree=cKDTree(coords);speeds=[]
    for m,_,reference in cases:
        if m.split!=partition:continue
        nodes=(m.depot,*m.stops);distance,snapped=tree.query([(node.lat,node.lng) for node in nodes])
        if np.any(distance>1e-6):raise ValueError('Synthetic points do not match their source road nodes.')
        metres=dijkstra(distance_graph,directed=True,indices=snapped)[:,snapped]
        mask=(~np.eye(len(nodes),dtype=bool))&(reference.values>0)&np.isfinite(metres)
        speeds.extend((3.6*metres[mask]/reference.values[mask]).tolist())
    if not speeds:raise ValueError('No valid speed proxies found.')
    return {'source':f'synthetic {partition} Cairo routes; shortest-network-distance divided by simulated duration (speed proxy, not measured or actual path speed)',
            'pair_count':len(speeds),'simulated_speed_proxy_kmh':{'p10':float(np.quantile(speeds,.1)),'median':float(np.median(speeds)),'p90':float(np.quantile(speeds,.9))},
            'public_transport_reference':meta.get('public_transport_reference'),
            'interpretation':'Public transport commercial speed is not courier driving speed; comparison is a plausibility context, not calibration proof.'}
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dataset',required=True);p.add_argument('--graph',required=True);p.add_argument('--partition',choices=['train','val','test'],default='test');p.add_argument('--output',required=True);a=p.parse_args();Path(a.output).write_text(json.dumps(run(a.dataset,a.graph,a.partition),indent=2,allow_nan=False)+'\n')
