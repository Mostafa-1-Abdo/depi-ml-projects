"""Train V2 service-time regressors on simulated observed stop dwell durations."""
from __future__ import annotations
import argparse
import pandas as pd
from .features import TIER2_FEATURES,read_cases,tier2_features
from .train_common import train_benchmark


def run(dataset,out_dir,seed=42,mlflow_dir=None,processed_dir=None):
    meta,cases=read_cases(dataset);frames={s:[] for s in ('train','val','test')}
    for manifest,_,_ in cases:
        x=tier2_features(manifest);x['target_seconds']=[s.observed_service_seconds for s in manifest.stops]
        x['planned_baseline']=[s.planned_service_seconds for s in manifest.stops]
        x['route_id']=manifest.route_id;x['stop_id']=[s.stop_id for s in manifest.stops];frames[manifest.split].append(x)
    splits={s:pd.concat(v,ignore_index=True) for s,v in frames.items()}
    return train_benchmark(splits,TIER2_FEATURES,out_dir,tier='tier2',target_name='simulated_observed_service_seconds',source_meta=meta,seed=seed,baseline_name='Simulated planned service',baseline_columns='planned_baseline',mlflow_dir=mlflow_dir,processed_dir=processed_dir)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dataset',required=True);p.add_argument('--out-dir',required=True);p.add_argument('--seed',type=int,default=42);p.add_argument('--mlflow-dir');p.add_argument('--processed-dir');a=p.parse_args();run(a.dataset,a.out_dir,a.seed,a.mlflow_dir,a.processed_dir)
