"""Independent, reproducible CPU candidate experiments; select only on validation MAE."""
from __future__ import annotations
import json
import time
from pathlib import Path
import numpy as np
import pandas as pd
import joblib
from sklearn.metrics import mean_absolute_error,median_absolute_error,mean_squared_error,r2_score


def model_candidates(seed,tier=None):
    from lightgbm import LGBMRegressor
    from xgboost import XGBRegressor
    from catboost import CatBoostRegressor
    from sklearn.ensemble import ExtraTreesRegressor,HistGradientBoostingRegressor
    from sklearn.linear_model import Ridge
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    basic={
        'Ridge':make_pipeline(StandardScaler(),Ridge(alpha=1.)),
        'ExtraTrees':ExtraTreesRegressor(n_estimators=160,max_depth=18,min_samples_leaf=3,random_state=seed,n_jobs=4),
        'HistGradientBoosting':HistGradientBoostingRegressor(max_iter=220,max_leaf_nodes=31,learning_rate=.06,random_state=seed),
        'LightGBM':LGBMRegressor(n_estimators=220,learning_rate=.06,num_leaves=31,max_depth=8,random_state=seed,n_jobs=4,verbosity=-1),
        'XGBoost':XGBRegressor(n_estimators=220,learning_rate=.06,max_depth=6,subsample=.9,colsample_bytree=.9,random_state=seed,n_jobs=4,tree_method='hist'),
        'CatBoost':CatBoostRegressor(iterations=240,learning_rate=.06,depth=6,random_seed=seed,thread_count=4,verbose=False,allow_writing_files=False),
    }
    return basic | (advanced_candidates(seed,tier) if tier is not None else {})


def advanced_candidates(seed,tier):
    from sklearn.compose import TransformedTargetRegressor
    from sklearn.kernel_approximation import Nystroem
    from sklearn.linear_model import Lasso,Ridge
    from sklearn.neural_network import MLPRegressor
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from sklearn.svm import LinearSVR,SVR
    def scaled(model):
        return TransformedTargetRegressor(regressor=make_pipeline(StandardScaler(),model),transformer=StandardScaler())
    candidates={
        'Lasso':scaled(Lasso(alpha=.001,max_iter=5000)),
        'LinearSVR':scaled(LinearSVR(C=1,epsilon=.03,max_iter=30000,tol=.001,dual='auto',random_state=seed)),
        'LinearSVR_Primal':scaled(LinearSVR(C=1,epsilon=.03,loss='squared_epsilon_insensitive',max_iter=10000,dual=False,random_state=seed)),
        'ANN_MLP':scaled(MLPRegressor(hidden_layer_sizes=(64,32),max_iter=120,batch_size=256,learning_rate_init=.001,random_state=seed)),
    }
    if tier=='tier1':
        candidates['Approx_RBF_Ridge']=TransformedTargetRegressor(regressor=make_pipeline(StandardScaler(),Nystroem(gamma=.08,n_components=128,random_state=seed),Ridge(alpha=.2)),transformer=StandardScaler())
    else:
        candidates['RBF_SVR']=scaled(SVR(C=10,epsilon=.03,gamma='scale'))
    return candidates


def metrics(y,pred):
    return {'mae_seconds':float(mean_absolute_error(y,pred)), 'median_ae_seconds':float(median_absolute_error(y,pred)),
            'rmse_seconds':float(mean_squared_error(y,pred)**.5),'r2':None if np.ptp(y)==0 else float(r2_score(y,pred)),
            'bias_seconds':float(np.mean(np.asarray(pred)-np.asarray(y))),'rows':len(y)}


def train_benchmark(splits,features,out_dir,*,tier,target_name,source_meta,seed=42,baseline_name,baseline_columns,mlflow_dir=None,processed_dir=None):
    out=Path(out_dir);out.mkdir(parents=True,exist_ok=False)
    if processed_dir:
        target_dir=Path(processed_dir)/tier;target_dir.mkdir(parents=True,exist_ok=False)
        for split,frame in splits.items():
            export=frame.copy();export['split']=split;export['label_source_kind']='simulation'
            export.to_parquet(target_dir/f'{tier}_{split}.parquet',index=False,compression='zstd')
    tr,va,te=(splits[x] for x in ('train','val','test'))
    xs=[d[features].astype('float32') for d in (tr,va,te)];ys=[d['target_seconds'].to_numpy(dtype=float) for d in (tr,va,te)]
    pred_base=[d[baseline_columns].to_numpy(dtype=float) for d in (tr,va,te)]
    results=[];models={}; predictions={}
    def score(name,model,elapsed,predictions_,kind):
        vals=[np.maximum(0,np.asarray(p,dtype=float)) for p in predictions_]
        results.append({'model':name,'kind':kind,'fit_seconds':elapsed,**{split:metrics(y,p) for split,y,p in zip(('train','val','test'),ys,vals)}})
        predictions[name]=vals[2]
        if model is not None:models[name]=model
    median=float(np.median(ys[0]));score('Training median',None,0.,[np.full(len(y),median) for y in ys],'baseline')
    score(baseline_name,None,0.,pred_base,'baseline')
    for name,model in model_candidates(seed,tier).items():
        start=time.perf_counter();model.fit(xs[0],ys[0]);elapsed=time.perf_counter()-start
        score(name,model,elapsed,[model.predict(x) for x in xs],'trained')
        print(tier,name,'val MAE',results[-1]['val']['mae_seconds'],flush=True)
    # The held-out test scores are reported, but never used for winner selection.
    ranked=sorted(results,key=lambda r:r['val']['mae_seconds']);winner=min((r for r in results if r['kind']=='trained'),key=lambda r:r['val']['mae_seconds'])
    best=winner['model'];payload={'model':models[best],'tier':tier,'target_name':target_name,'feature_cols':features,
                                'source_kind':'simulation','selected_by':'validation MAE','model_name':best,'seed':seed}
    joblib.dump(payload,out/'best_model.joblib',compress=3)
    report={'schema_version':1,'data_kind':'SYNTHETIC — not real Egyptian operations','tier':tier,'target':target_name,'seed':seed,
            'dataset_route_count':source_meta['route_count'],'dataset_seed':source_meta['seed'],'split_routes':source_meta['route_split_counts'],
            'features':features,'best_trained_model':best,'best_overall_validation_method':ranked[0]['model'],
            'selection_metric':'validation MAE; no test-based selection','results':results,
            'limitation':'All labels generated by the simulator. No real Egyptian accuracy, deployment readiness or transfer claim.'}
    (out/'benchmark.json').write_text(json.dumps(report,indent=2,ensure_ascii=False,allow_nan=False)+'\n',encoding='utf-8')
    rows=[]
    for r in results:
        rows.append({'model':r['model'],'kind':r['kind'],'fit_seconds':r['fit_seconds'],**{f'{split}_{metric}':value for split in ('train','val','test') for metric,value in r[split].items()}})
    pd.DataFrame(rows).to_csv(out/'benchmark.csv',index=False)
    pred=te[[col for col in ('route_id','from_stop_id','to_stop_id','stop_id') if col in te]].copy();pred['target_seconds']=ys[2]
    for name,values in predictions.items():pred[name]=values
    pred.to_csv(out/'test_predictions.csv',index=False)
    if mlflow_dir: log_report(out,mlflow_dir)
    print(json.dumps({'tier':tier,'best_model':best,'best_overall':ranked[0]['model'],'winner_validation':winner['val'],'winner_test':winner['test']},indent=2),flush=True)
    return report


def log_report(artifact_dir, mlflow_dir, only_methods=None):
    """Log an already-completed benchmark to V2's separate tracking database."""
    import mlflow
    out=Path(artifact_dir).resolve();report=json.loads((out/'benchmark.json').read_text())
    root=Path(mlflow_dir).resolve();root.mkdir(parents=True,exist_ok=True)
    mlflow.set_tracking_uri('sqlite:///'+str(root/'mlflow.db'))
    name=f"OptiMileV2_Synthetic_{report['tier']}";exp=mlflow.get_experiment_by_name(name)
    exp_id=exp.experiment_id if exp else mlflow.create_experiment(name,artifact_location=(root/'mlruns'/name).as_uri())
    for row in report['results']:
        if only_methods is not None and row['model'] not in only_methods: continue
        with mlflow.start_run(experiment_id=exp_id,run_name=row['model']):
            mlflow.log_params({'data_kind':'simulation','seed':report['seed'],'algorithm':row['model'],'target':report['target'],
                               'selected_by':'validation_mae','dataset_routes':report['dataset_route_count']})
            mlflow.log_metrics({'fit_seconds':row['fit_seconds'],**{f'{split}_{key}':val for split in ('train','val','test') for key,val in row[split].items() if val is not None}})
            if row['model']==report['best_trained_model']:
                mlflow.log_artifact(str(out/'best_model.joblib'));mlflow.log_artifact(str(out/'benchmark.json'))
