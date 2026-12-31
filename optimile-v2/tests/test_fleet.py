import importlib.util
import unittest
from dataclasses import replace
from src.localization.schema import Depot,Stop,RouteManifest,TravelMatrix
from src.routing.fleet import solve_fleet

HAS_ORTOOLS=importlib.util.find_spec('ortools') is not None
class FleetTests(unittest.TestCase):
    def setUp(self):
        self.route=RouteManifest('wave',Depot('D',0,0,'fixture','D'),(
            Stop('A',0,1,volume_cm3=60,has_time_window=True,tw_start_h=0,tw_end_h=30/3600,planned_service_seconds=10),
            Stop('B',0,2,volume_cm3=40,has_time_window=True,tw_start_h=0,tw_end_h=30/3600,planned_service_seconds=10),
            Stop('C',0,3,volume_cm3=40,has_time_window=False,planned_service_seconds=10),
        ),'fixture','test')
        self.matrix=TravelMatrix(('D','A','B','C'),[[0,10,10,50],[10,0,40,10],[10,40,0,10],[50,10,10,0]],'fixture','test')
        self.vehicles=[{'vehicle_id':'large','capacity_cm3':100},{'vehicle_id':'small','capacity_cm3':40}]

    @unittest.skipUnless(HAS_ORTOOLS,'optional OR-Tools dependency')
    def test_heterogeneous_capacity_and_hard_windows_cover_all_stops(self):
        report=solve_fleet(self.route,self.matrix,self.vehicles,time_limit_seconds=1)
        self.assertEqual(report['status'],'feasible')
        self.assertEqual(report['used_vehicle_count'],2)
        routes=report['vehicle_routes']
        self.assertEqual(sorted(s for v in routes for s in v['sequence'][1:]),['A','B','C'])
        self.assertTrue(all(v['volume_cm3']<=v['capacity_cm3'] and v['schedule']['window_feasible'] for v in routes))
        self.assertEqual(next(v for v in routes if v['vehicle_id']=='large')['sequence'],['D','A','C'])
    @unittest.skipUnless(HAS_ORTOOLS,'optional OR-Tools dependency')
    def test_capacity_only_explicitly_ignores_windows(self):
        a,b,c=self.route.stops
        route=replace(self.route,stops=(replace(a,tw_start_h=None,tw_end_h=None),b,c))
        report=solve_fleet(route,self.matrix,self.vehicles,capacity_only=True,time_limit_seconds=1)
        self.assertEqual(report['status'],'feasible')
        self.assertTrue(all(v['schedule'] is None for v in report['vehicle_routes']))
    def test_missing_volume_unknown_windows_and_capacity_failure(self):
        a,b,c=self.route.stops
        with self.assertRaisesRegex(ValueError,'Missing aggregate parcel volume'):
            solve_fleet(replace(self.route,stops=(replace(a,volume_cm3=None),b,c)),self.matrix,self.vehicles)
        with self.assertRaisesRegex(ValueError,'Unknown time window'):
            solve_fleet(replace(self.route,stops=(replace(a,tw_start_h=None,tw_end_h=None),b,c)),self.matrix,self.vehicles)
        result=solve_fleet(self.route,self.matrix,[{'vehicle_id':'v','capacity_cm3':10}])
        self.assertEqual(result['status'],'no_solution_found')

    def test_capacity_messages_explain_total_and_indivisible_stops(self):
        result = solve_fleet(self.route, self.matrix, [{'vehicle_id':'v','capacity_cm3':50}])
        self.assertEqual(result['status'], 'no_solution_found')
        self.assertIn('0.140 L', result['reason'])
        self.assertIn('0.050 L', result['reason'])
        self.assertIn('Stop A needs 0.060 L', result['reason'])
        # Enough pooled capacity does not let a single stop exceed a vehicle.
        result = solve_fleet(self.route, self.matrix, [
            {'vehicle_id': str(i), 'capacity_cm3': 50} for i in range(3)
        ])
        self.assertIn('Stop A needs 0.060 L', result['reason'])
        self.assertNotIn('Delivery volume needs', result['reason'])

    def test_automatic_capacity_respects_indivisible_and_rounded_demands(self):
        from src.routing.fleet import automatic_capacity
        route = replace(self.route, stops=tuple(
            Stop(str(i), 0, float(i), volume_cm3=1000, has_time_window=False)
            for i in range(1, 5)
        ))
        self.assertEqual(automatic_capacity(route, 3), 2000)
        fractional = replace(route, stops=tuple(
            replace(s, volume_cm3=0.1) for s in route.stops
        ))
        self.assertEqual(automatic_capacity(fractional, 3), 2)
