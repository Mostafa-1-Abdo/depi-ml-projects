"""Run the isolated V2 three-stage prediction and routing system on a manifest."""
import argparse,json
from pathlib import Path
from src.localization.schema import RouteManifest,TravelMatrix
from .predictor import predict_route

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--manifest',required=True);p.add_argument('--road-matrix',required=True);p.add_argument('--artifact-root',required=True);p.add_argument('--vehicles');p.add_argument('--enforce-windows',action='store_true');p.add_argument('--out',required=True);a=p.parse_args()
    read=lambda f:json.loads(Path(f).read_text())
    result=predict_route(RouteManifest.from_dict(read(a.manifest)),TravelMatrix.from_dict(read(a.road_matrix)),a.artifact_root,enforce_windows=a.enforce_windows,vehicles=read(a.vehicles) if a.vehicles else None)
    path=Path(a.out);path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('x',encoding='utf-8') as f:json.dump(result,f,ensure_ascii=False,allow_nan=False,indent=2)
    print(result['status'],result['tier1_model'],result['tier2_model'],result['tier3_method'])
