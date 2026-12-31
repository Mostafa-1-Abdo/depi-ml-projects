import json
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs,urlsplit

from src.localization.bulk import export_bulk_csv
from src.localization.road_batch import export_road_cases
from src.localization.schema import Depot,RouteManifest,TravelMatrix
from src.routing.benchmark import benchmark_route
from src.routing.schedule import evaluate_schedule

class RoadBatchTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        csv=self.root/'routes.csv'
        csv.write_text('route_id,station_code,stop_id,lat,lng,has_time_window,planned_service_seconds,driver_visit_index\n'
                       'a,D,A,30,32,false,10,1\na,D,B,30,33,false,20,2\nb,D,C,30,34,false,30,1\n')
        export_bulk_csv(csv,self.root/'bulk',depots={'D':Depot('D',30,31,'fixture','DEPOT')},source_kind='fixture',source_name='test')
        self.index=self.root/'bulk/cases.json'

    @staticmethod
    def fake(url,timeout):
        parsed=urlsplit(url); coords=parsed.path.rsplit('/',1)[1].split(';')
        lng=[float(c.split(',')[0]) for c in coords]
        q=parse_qs(parsed.query)
        sources=[int(x) for x in q['sources'][0].split(';')]
        targets=[int(x) for x in q['destinations'][0].split(';')]
        return {'code':'Ok','durations':[[abs(lng[s]-lng[t])*10 for t in targets] for s in sources]}

    def test_end_to_end_bulk_to_matrix_to_benchmark_and_schedule(self):
        summary=export_road_cases(self.index,self.root/'road',max_routes=1,source_name='mock estimate',fetch=self.fake,block_size=1)
        self.assertEqual(summary['unprocessed_route_count'],1)
        case=json.loads((self.root/'road/cases.json').read_text())[0]
        manifest=RouteManifest.from_dict(json.loads((self.root/'road'/case['manifest']).read_text()))
        matrix=TravelMatrix.from_dict(json.loads((self.root/'road'/case['matrix']).read_text()))
        bench=benchmark_route(manifest,matrix,methods=['exact'])
        result=evaluate_schedule(manifest,matrix,bench['results'][0]['sequence'])
        self.assertEqual(result['completion_seconds'],50)
        self.assertEqual(matrix.source_kind,'road_network_estimate')
        self.assertTrue(result['window_feasible'])

    def test_request_failure_leaves_no_partial_output(self):
        with self.assertRaises(ValueError):
            export_road_cases(self.index,self.root/'road',max_routes=2,source_name='mock',fetch=lambda *_:{'code':'NoTable'})
        self.assertFalse((self.root/'road').exists())
