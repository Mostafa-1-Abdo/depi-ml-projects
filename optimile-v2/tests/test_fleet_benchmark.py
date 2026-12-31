import importlib.util,json,unittest
from pathlib import Path
from src.localization.schema import RouteManifest,TravelMatrix
from src.routing.fleet_benchmark import compare_fleet

HAS_ORTOOLS=importlib.util.find_spec('ortools') is not None
FIXTURE=Path(__file__).resolve().parents[1]/'examples/localization/fleet_fixture'

@unittest.skipUnless(HAS_ORTOOLS,'optional OR-Tools dependency')
class FleetBenchmarkTests(unittest.TestCase):
    def setUp(self):
        self.route=RouteManifest.from_dict(json.loads((FIXTURE/'manifest.json').read_text()))
        self.matrix=TravelMatrix.from_dict(json.loads((FIXTURE/'matrix.json').read_text()))
        self.vehicles=json.loads((FIXTURE/'vehicles.json').read_text())
    def test_both_methods_validate_and_report_matched_cost(self):
        result=compare_fleet(self.route,self.matrix,self.vehicles,time_limit_seconds=1)
        self.assertTrue(result['both_feasible'])
        for row in result['results'].values():
            self.assertEqual(sorted(x for v in row['vehicle_routes'] for x in v['sequence'][1:]),['A','B','C'])
            self.assertTrue(all(v['schedule']['window_feasible'] for v in row['vehicle_routes'] if v['used']))
        a,b=result['results']['greedy_append']['total_drive_seconds'],result['results']['ortools']['total_drive_seconds']
        self.assertEqual(result['drive_seconds_saved_vs_greedy'],a-b)
    def test_no_savings_claim_if_comparison_not_feasible(self):
        result=compare_fleet(self.route,self.matrix,[{'vehicle_id':'small','capacity_cm3':10}],time_limit_seconds=1)
        self.assertFalse(result['both_feasible']);self.assertIsNone(result['drive_seconds_saved_vs_greedy'])
