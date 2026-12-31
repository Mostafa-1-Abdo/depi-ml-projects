"""Evaluate additional candidates with unchanged features and preexisting temporal partitions."""
import argparse,json,time,warnings
from pathlib import Path
import numpy as np
import pandas as pd
import joblib
from .train_common import advanced_candidates,model_candidates,metrics,log_report


def run(workspace,processed,tier,log_mlflow=True,refit=None):
    root=Path(workspace);out=root/'artifacts'/tier;report=json.loads((out/'benchmark.json').read_text());f=report['features'];seed=report['seed']
    splits=[pd.read_parquet(Path(processed)/tier/f'{tier}_{s}.parquet') for s in ('train','val','test')]
    xs=[d[f].astype('float32') for d in splits];ys=[d.target_seconds.to_numpy(dtype=float) for d in splits]
    refit=set(refit or []);existing={r['model'] for r in report['results']} - refit;new_methods=[];new_models={};preds=pd.read_csv(out/'test_predictions.csv')
    results=[r for r in report['results'] if r['model'] not in refit]
    for name,model in advanced_candidates(seed,tier).items():
        if name in existing:continue
        start=time.perf_counter()
        with warnings.catch_warnings(record=True) as captured:
            warnings.simplefilter('always');model.fit(xs[0],ys[0])
        elapsed=time.perf_counter()-start
        pp=[np.maximum(0,np.asarray(model.predict(x),dtype=float)) for x in xs]
        row={'model':name,'kind':'trained','fit_seconds':elapsed,'fit_warnings':[str(w.message) for w in captured],**{s:metrics(y,p) for s,y,p in zip(('train','val','test'),ys,pp)}}
        results.append(row);new_methods.append(name);new_models[name]=model;preds[name]=pp[-1];print(tier,name,'val MAE',row['val']['mae_seconds'],flush=True)
    if not new_methods:return report
    winner=min((r for r in results if r['kind']=='trained'),key=lambda r:r['val']['mae_seconds']);best=winner['model']
    current=joblib.load(out/'best_model.joblib')
    if best in new_models or current.get('model_name')!=best:
        model=new_models.get(best)
        if model is None:
            model=model_candidates(seed,tier)[best];model.fit(xs[0],ys[0])
        payload={'model':model,'tier':tier,'target_name':report['target'],'feature_cols':f,'source_kind':'simulation','selected_by':'validation MAE','model_name':best,'seed':seed}
        tmp=out/'best_model.tmp';joblib.dump(payload,tmp,compress=3);tmp.replace(out/'best_model.joblib')
    report.update(results=results,best_trained_model=best,best_overall_validation_method=min(results,key=lambda r:r['val']['mae_seconds'])['model'],
                  test_note='Additional candidate families were explored after initial report review, but selected only by validation MAE; test was not used for model choice. Treat the reported fixed synthetic test as development evidence.')
    (out/'benchmark.json').write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')
    pd.DataFrame([{'model':r['model'],'kind':r['kind'],'fit_seconds':r['fit_seconds'],**{f'{split}_{metric}':value for split in ('train','val','test') for metric,value in r[split].items()}} for r in results]).to_csv(out/'benchmark.csv',index=False)
    preds.to_csv(out/'test_predictions.csv',index=False)
    if log_mlflow:log_report(out,root,only_methods=new_methods)
    print(tier,'winner after extension',best,'validation MAE',winner['val']['mae_seconds'],'test MAE',winner['test']['mae_seconds'],flush=True)
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--workspace',required=True);p.add_argument('--processed',required=True);p.add_argument('--tier',choices=['tier1','tier2'],required=True);p.add_argument('--no-mlflow',action='store_true');p.add_argument('--refit',nargs='*');a=p.parse_args();run(a.workspace,a.processed,a.tier,not a.no_mlflow,a.refit)
