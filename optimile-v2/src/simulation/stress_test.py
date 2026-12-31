"""Independent-seed and larger-route synthetic checks without model selection.

Reuses the public road graph and already-trained V2 artifacts. This probes
stability in the same simulator, not generalization to actual courier data.
"""
import argparse,json
from pathlib import Path
from statistics import fmean
import numpy as np
from .generate import generate_dataset
from .features import read_cases
from .predictor import load_artifact,predict_travel_matrix,predict_service
from .road_graph import load_graph
from src.routing.benchmark import benchmark_route

METHODS=['nearest_neighbor','nn_local_search','ortools','ppo']
SCENARIOS=[('independent_seed',2027,32,12,25),('larger_routes',2028,16,35,50)]

def run(graph_path,artifact_root,output_dir):
    graph=load_graph(graph_path);root=Path(artifact_root);out=Path(output_dir)
    out.mkdir(parents=True,exist_ok=False)
    t1=load_artifact(root/'tier1'/'best_model.joblib','tier1');t2=load_artifact(root/'tier2'/'best_model.joblib','tier2')
    results=[]
    for name,seed,count,lo,hi in SCENARIOS:
        dataset=out/name
        generate_dataset(graph,dataset,routes=count,min_stops=lo,max_stops=hi,seed=seed,osm_source='Geofabrik Egypt 2026-12-01')
        _,cases=read_cases(dataset);rows=[]
        for manifest,base,reference in cases:
            pred=predict_travel_matrix(manifest,base,t1)
            planned=predict_service(manifest,t2);mask=~np.eye(len(manifest.node_ids),dtype=bool)
            report=benchmark_route(planned,pred,reference_matrix=reference,methods=METHODS,artifacts_dir=root/'tier3'/'ppo_candidate',ortools_seconds=1)
            order=[manifest.node_ids.index(x) for x in manifest.driver_order]
            baseline=sum(float(reference.values[a,b]) for a,b in zip(order,order[1:]))
            rows.append({'route_id':manifest.route_id,'stops':len(manifest.stops),
                         'matrix_mae_s':float(np.abs(pred.values[mask]-reference.values[mask]).mean()),
                         'service_mae_s':fmean(abs(x.observed_service_seconds-y.planned_service_seconds) for x,y in zip(manifest.stops,planned.stops)),
                         'baseline_drive_s':baseline,
                         'methods':[{**{k:r[k] for k in ('method','reference_drive_seconds','elapsed_seconds')},
                                      'synthetic_saving_pct':100*(baseline-r['reference_drive_seconds'])/baseline} for r in report['results']]})
            print(name,manifest.route_id,len(manifest.stops),flush=True)
        results.append({'scenario':name,'seed':seed,'routes':count,'min_stops':lo,'max_stops':hi,
                        'matrix_mae_s':fmean(r['matrix_mae_s'] for r in rows),'service_mae_s':fmean(r['service_mae_s'] for r in rows),
                        'methods':{method:{'mean_synthetic_saving_pct':fmean(next(x['synthetic_saving_pct'] for x in r['methods'] if x['method']==method) for r in rows),
                                           'mean_elapsed_s':fmean(next(x['elapsed_seconds'] for x in r['methods'] if x['method']==method) for r in rows)} for method in METHODS},
                        'routes_detail':rows})
        payload={'scope':'Extra synthetic-only robustness check with unseen random seeds and larger stops, no tuning, no true Egyptian operational data. No change to validation-selected champion models. Same simulator generates all outcomes.','scenarios':results}
        (out/'independent_synthetic_stress_test.json').write_text(json.dumps(payload,indent=2,allow_nan=False)+'\n')
    return payload

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--graph',required=True);p.add_argument('--artifact-root',required=True);p.add_argument('--output-dir',required=True);a=p.parse_args();run(a.graph,a.artifact_root,a.output_dir)
