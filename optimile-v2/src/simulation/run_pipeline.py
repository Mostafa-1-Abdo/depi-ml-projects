"""Train, evaluate and package a complete, isolated V2 simulation experiment.

Use a fresh workspace for a new run. Input is the generated synthetic dataset.
Existing V1 artifacts, code and tracking database are never touched.
"""
from __future__ import annotations
import argparse,json,shutil,sys
from pathlib import Path
from importlib.metadata import version

from .train_tier1 import run as train_tier1
from .train_tier2 import run as train_tier2
from .evaluate_tier3 import run as evaluate_tier3


def package_tier3(artifact_root,ppo_dir):
    root=Path(artifact_root)/'tier3';strategy=json.loads((root/'best_strategy.json').read_text())
    if ppo_dir is not None:
        src=Path(ppo_dir)
        if strategy['selected_method']=='ppo':
            for name in ('tier3_config.json','tier3_ppo_policy.pt'):
                shutil.copy2(src/name,root/name)
        # The PPO candidate is retained for reproducibility, but only selected method is served.
        dest=root/'ppo_candidate'
        if not dest.exists():shutil.copytree(src,dest)


def log_tier3(workspace):
    import mlflow
    root=Path(workspace).resolve();art=root/'artifacts'/'tier3';report=json.loads((art/'benchmark.json').read_text())
    mlflow.set_tracking_uri('sqlite:///'+str(root/'mlflow.db'))
    name='OptiMileV2_Synthetic_tier3';exp=mlflow.get_experiment_by_name(name)
    ident=exp.experiment_id if exp else mlflow.create_experiment(name,artifact_location=(root/'mlruns'/name).as_uri())
    for method in sorted({r['method'] for r in report['results']}):
        with mlflow.start_run(experiment_id=ident,run_name=method):
            mlflow.log_params({'data_kind':'simulation','method':method,'selected_by':'validation reference drive time'})
            for r in report['results']:
                if r['method']==method:mlflow.log_metrics({f"{r['split']}_{k}":v for k,v in r.items() if k not in {'split','method'} and v is not None})
            if method==report['strategy']['selected_method']:mlflow.log_artifact(str(art/'best_strategy.json'))
            if method=='ppo' and (art/'ppo_candidate'/'ppo_training_history.json').is_file():
                mlflow.log_artifact(str(art/'ppo_candidate'/'ppo_training_history.json'))


def finalize_workspace(workspace,dataset,ppo_dir=None):
    root=Path(workspace);art=root/'artifacts';package_tier3(art,ppo_dir)
    reports=root/'reports';reports.mkdir(parents=True,exist_ok=True)
    meta=json.loads((Path(dataset)/'metadata.json').read_text())
    tiers={t:json.loads((art/t/'benchmark.json').read_text()) for t in ('tier1','tier2','tier3')}
    dependencies={}
    for p in ('numpy','pandas','scipy','scikit-learn','joblib','lightgbm','xgboost','catboost','torch','ortools','mlflow','pyarrow'):
        try:dependencies[p]=version(p)
        except Exception:dependencies[p]=None
    summary={'schema_version':1,'source_kind':'simulation','dataset':meta,'tier1':tiers['tier1'],'tier2':tiers['tier2'],'tier3':tiers['tier3'],
             'environment':{'python':sys.version,'versions':dependencies},'scope':'Completed synthetic pilot experiment, not validation on actual courier operations. Preserve V1 and test real data separately.'}
    (reports/'v2_experiment_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2,allow_nan=False)+'\n')
    (reports/'environment.json').write_text(json.dumps(summary['environment'],indent=2)+'\n')
    for t in ('tier1','tier2','tier3'):shutil.copy2(art/t/'benchmark.csv',reports/f'{t}_benchmark.csv')
    return summary


def run(dataset,workspace,processed_dir,*,seed=42,skip_ppo=False,no_mlflow=False):
    root=Path(workspace).resolve()
    if root.exists():raise FileExistsError('Choose a fresh isolated V2 workspace.')
    root.mkdir(parents=True);art=root/'artifacts';art.mkdir()
    ml=None if no_mlflow else root
    train_tier1(dataset,art/'tier1',seed,ml,processed_dir)
    train_tier2(dataset,art/'tier2',seed,ml,processed_dir)
    ppo=None
    if not skip_ppo:
        from .train_tier3_ppo import run as train_ppo
        ppo=root/'ppo_candidate';train_ppo(dataset,ppo,seed=seed)
    evaluate_tier3(dataset,art,art/'tier3',ppo)
    summary=finalize_workspace(root,dataset,ppo)
    if not no_mlflow:log_tier3(root)
    return summary

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dataset',required=True);p.add_argument('--workspace',required=True);p.add_argument('--processed-dir',required=True);p.add_argument('--seed',type=int,default=42);p.add_argument('--skip-ppo',action='store_true');p.add_argument('--no-mlflow',action='store_true');a=p.parse_args();run(a.dataset,a.workspace,a.processed_dir,seed=a.seed,skip_ppo=a.skip_ppo,no_mlflow=a.no_mlflow)
