import json,tempfile,unittest
from dataclasses import replace
from pathlib import Path
from src.localization.schema import Depot,Stop,RouteManifest,TravelMatrix
from src.localization.readiness import audit_cases

class ReadinessTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
        self.route=RouteManifest('A',Depot('D',0,0,'test','D'),(Stop('X',1,1,packages=1,volume_cm3=10,max_pkg_volume_cm3=10,has_time_window=False,planned_service_seconds=10,observed_service_seconds=12),),'company','unit test',split='train',departure_date='2026-01-02')
    def put(self,name,data):
        (self.root/name).write_text(json.dumps(data),encoding='utf-8')
    def test_estimates_not_observed_and_invalid_and_temporal_flags(self):
        self.put('a.json',self.route.to_dict());self.put('b.json',replace(self.route,route_id='B',split='test',departure_date='2026-01-01').to_dict())
        self.put('m.json',TravelMatrix(('D','X'),[[0,10],[20,0]],'road_network_estimate','test').to_dict())
        self.put('r.json',TravelMatrix(('D','X'),[[0,11],[21,0]],'observed','test').to_dict())
        self.put('cases.json',[{'manifest':'a.json','matrix':'m.json','reference_matrix':'r.json'},{'manifest':'b.json','matrix':'r.json'}, {'manifest':'a.json'}, {'manifest':'missing.json'}])
        result=audit_cases(self.root/'cases.json')
        self.assertEqual(result['valid_unique_case_count'],2);self.assertEqual(len(result['invalid_cases']),1)
        self.assertEqual(len(result['duplicates']),1);self.assertEqual(len(result['temporal_overlap_flags']),1)
        train=next(c['counts'] for c in result['cohorts'] if c['split']=='train')
        self.assertEqual(train['directed_edges_road_network_estimate'],2)
        self.assertEqual(train['training_stage_observed_travel_targets'],0)
        self.assertEqual(train['routes_with_reference_observed'],1)
        self.assertEqual(train['routes_with_window_solver_inputs'],1)
    def test_sparse_labels_preserve_coverage(self):
        self.put('a.json',self.route.to_dict())
        (self.root/'legs.csv').write_text('from_stop_id,to_stop_id,travel_time_seconds,source_kind,source_name\nD,X,15,observed,unit\n')
        self.put('cases.json',[{'manifest':'a.json','legs':'legs.csv'}])
        row=audit_cases(self.root/'cases.json')['cohorts'][0]['counts']
        self.assertEqual(row['sparse_edges'],1);self.assertEqual(row['possible_directed_edges'],2)
        self.assertEqual(row['training_stage_observed_travel_targets'],1)
        self.assertEqual(row.get('routes_ready_for_classical_routing',0),0)
