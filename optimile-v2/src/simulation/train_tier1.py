"""Train new V2 travel-time regressors on synthetic, temporally split Cairo routes."""
from __future__ import annotations
import argparse
import pandas as pd
from .features import TIER1_FEATURES,read_cases,tier1_features
from .train_common import train_benchmark


def run(dataset,out_dir,seed=42,mlflow_dir=None,processed_dir=None):
    meta,cases=read_cases(dataset);frames={s:[] for s in ('train','val','test')}
    for manifest,base,target in cases:
        x,i,j=tier1_features(manifest,base);x['target_seconds']=target.values[i,j];x['route_id']=manifest.route_id
        x['from_stop_id']=[manifest.node_ids[k] for k in i];x['to_stop_id']=[manifest.node_ids[k] for k in j];frames[manifest.split].append(x)
    splits={s:pd.concat(v,ignore_index=True) for s,v in frames.items()}
    return train_benchmark(splits,TIER1_FEATURES,out_dir,tier='tier1',target_name='simulated_transit_seconds',source_meta=meta,seed=seed,baseline_name='Static road estimate',baseline_columns='static_road_seconds',mlflow_dir=mlflow_dir,processed_dir=processed_dir)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dataset',required=True);p.add_argument('--out-dir',required=True);p.add_argument('--seed',type=int,default=42);p.add_argument('--mlflow-dir');p.add_argument('--processed-dir');a=p.parse_args();run(a.dataset,a.out_dir,a.seed,a.mlflow_dir,a.processed_dir)
