"""Select V2 routing strategy on validation synthetic reference costs; score test separately."""
from __future__ import annotations
import argparse,json,math
from pathlib import Path
from statistics import fmean
import pandas as pd
from .features import read_cases
from .predictor import load_artifact,predict_travel_matrix,predict_service
from src.routing.benchmark import benchmark_route

METHODS=['input_order','nearest_neighbor','nn_local_search','ortools']


def run(dataset,artifact_root,out_dir,ppo_dir=None):
    root=Path(artifact_root);out=Path(out_dir);out.mkdir(parents=True,exist_ok=False)
    meta,cases=read_cases(dataset);t1=load_artifact(root/'tier1'/'best_model.joblib','tier1');t2=load_artifact(root/'tier2'/'best_model.joblib','tier2')
    methods=METHODS+(['ppo'] if ppo_dir else []);rows=[];matrix_errors=[];service_abs=[]
    for manifest,base,target in cases:
        if manifest.split not in ('val','test'):continue
        pred=predict_travel_matrix(manifest,base,t1);planned=predict_service(manifest,t2)
        for expected,estimated in zip(manifest.stops,planned.stops):service_abs.append({'split':manifest.split,'absolute_error':abs(expected.observed_service_seconds-estimated.planned_service_seconds)})
        report=benchmark_route(planned,pred,reference_matrix=target,methods=methods,artifacts_dir=ppo_dir,ortools_seconds=1)
        matrix_errors.append({'route_id':manifest.route_id,'split':manifest.split,**report['matrix_difference']})
        order=[manifest.node_ids.index(node) for node in manifest.driver_order];driver_cost=math.fsum(float(target.values[i,j]) for i,j in zip(order,order[1:]))
        for row in report['results']:
            rows.append({'route_id':manifest.route_id,'split':manifest.split,'method':row['method'],
                         'objective_drive_seconds':row['objective_drive_seconds'],'reference_drive_seconds':row['reference_drive_seconds'],
                         'reference_optimized_drive_seconds':row['reference_optimized_drive_seconds'],
                         'reference_gap_pct':row['reference_gap_pct'],'synthetic_driver_reference_drive_seconds':driver_cost,
                         'reference_saving_vs_synthetic_driver_pct':None if driver_cost<=0 else 100*(driver_cost-row['reference_drive_seconds'])/driver_cost,
                         'elapsed_seconds':row['elapsed_seconds']})
        print('routing',manifest.split,manifest.route_id,flush=True)
    df=pd.DataFrame(rows);df.to_csv(out/'tier3_route_results.csv',index=False)
    pd.DataFrame(matrix_errors).to_csv(out/'matrix_errors.csv',index=False)
    summaries=[]
    for (split,method),group in df.groupby(['split','method']):
        summaries.append({'split':split,'method':method,'route_count':len(group),
                          'mean_reference_drive_seconds':float(group.reference_drive_seconds.mean()),
                          'mean_reference_gap_pct':float(group.reference_gap_pct.mean()),
                          'mean_reference_saving_vs_synthetic_driver_pct':float(group.reference_saving_vs_synthetic_driver_pct.mean()),
                          'mean_elapsed_seconds':float(group.elapsed_seconds.mean())})
    winner=min((r for r in summaries if r['split']=='val' and r['method']!='input_order'),key=lambda r:r['mean_reference_drive_seconds'])
    strategy={'schema_version':1,'source_kind':'simulation','selected_method':winner['method'],'selected_by':'minimum mean simulated-reference driving time on validation routes','tier1_model':t1['model_name'],'tier2_model':t2['model_name'], 'ppo_evaluated':bool(ppo_dir)}
    test=next(r for r in summaries if r['method']==winner['method'] and r['split']=='test')
    report={'data_kind':'SYNTHETIC','strategy':strategy,'validation_winner':winner,'test_winner':test,'results':summaries,
            'matrix_mean_mae_seconds':{s:fmean(x['mae_seconds'] for x in matrix_errors if x['split']==s) for s in ('val','test')},
            'service_mae_seconds':{s:fmean(x['absolute_error'] for x in service_abs if x['split']==s) for s in ('val','test')},
            'limitations':'Simulated reference costs and simulated stochastic driver order; not measured savings or human baseline. Model selection used validation only. Time-window/fleet solver is separate from unconstrained comparison.'}
    (out/'best_strategy.json').write_text(json.dumps(strategy,indent=2)+'\n');(out/'benchmark.json').write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')
    pd.DataFrame(summaries).to_csv(out/'benchmark.csv',index=False)
    print(json.dumps(report,indent=2),flush=True);return report

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dataset',required=True);p.add_argument('--artifact-root',required=True);p.add_argument('--out-dir',required=True);p.add_argument('--ppo-dir');a=p.parse_args();run(a.dataset,a.artifact_root,a.out_dir,a.ppo_dir)
