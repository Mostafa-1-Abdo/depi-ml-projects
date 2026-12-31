import unittest
from dataclasses import replace
from src.localization.schema import Depot, Stop, RouteManifest, TravelMatrix
from src.routing.schedule import evaluate_schedule


class ScheduleTests(unittest.TestCase):
    def setUp(self):
        self.route = RouteManifest('r', Depot('D', 30, 31, 'fixture', 'D'), (
            Stop('A', 30, 31.1, has_time_window=True, tw_start_h=1, tw_end_h=2, planned_service_seconds=120),
            Stop('B', 30, 31.2, has_time_window=True, tw_start_h=0, tw_end_h=1, planned_service_seconds=90),
        ), 'fixture', 'unit')
        self.matrix = TravelMatrix(('B', 'D', 'A'), [[0,30,20],[50,0,60],[240,25,0]], 'fixture','times')

    def test_waiting_lateness_and_identity_aligned_costs(self):
        result = evaluate_schedule(self.route, self.matrix, ['D','A','B'])
        a,b = result['stops']
        self.assertEqual(a['arrival_seconds'],60)
        self.assertEqual(a['wait_seconds'],3540)
        self.assertEqual(b['arrival_seconds'],3960)
        self.assertEqual(b['lateness_seconds'],360)
        self.assertEqual(result['completion_seconds'],4050)
        self.assertEqual(result['drive_seconds'],300)
        self.assertFalse(result['window_feasible'])

    def test_unknown_service_propagates_but_explicit_assumption_supported(self):
        a,b = self.route.stops
        route = replace(self.route, stops=(replace(a,planned_service_seconds=None),b))
        unknown = evaluate_schedule(route,self.matrix,['D','A','B'])
        self.assertIsNone(unknown['completion_seconds'])
        self.assertIsNone(unknown['stops'][1]['arrival_seconds'])
        self.assertIsNone(unknown['window_feasible'])
        supplied = evaluate_schedule(route,self.matrix,['D','A','B'],assumed_service_seconds=120)
        self.assertEqual(supplied['assumed_service_stop_count'],1)
        self.assertEqual(supplied['completion_seconds'],4050)

    def test_unknown_windows_not_silently_treated_as_unconstrained(self):
        a,b = self.route.stops
        route = replace(self.route, stops=(replace(a,tw_start_h=None,tw_end_h=None),b))
        result = evaluate_schedule(route,self.matrix,['D','A','B'])
        self.assertIsNone(result['completion_seconds'])
        self.assertEqual(result['unknown_window_stop_count'],1)
        self.assertIsNone(result['window_feasible'])

    def test_observed_and_planned_not_mixed_and_invalid_order(self):
        result = evaluate_schedule(self.route,self.matrix,['D','A','B'],service_source='observed')
        self.assertIsNone(result['stops'][0]['service_seconds'])
        with self.assertRaises(ValueError):
            evaluate_schedule(self.route,self.matrix,['D','A','A'])
