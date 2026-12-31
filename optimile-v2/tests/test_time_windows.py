import importlib.util
import unittest
from dataclasses import replace
from src.localization.schema import Depot, Stop, RouteManifest, TravelMatrix
from src.routing.time_windows import solve_time_windows

HAS_ORTOOLS=importlib.util.find_spec('ortools') is not None

class TimeWindowsTests(unittest.TestCase):
    def setUp(self):
        self.manifest=RouteManifest('toy',Depot('D',0,0,'fixture','D'),(
            Stop('A',0,1,has_time_window=False,planned_service_seconds=20),
            Stop('B',0,2,has_time_window=True,tw_start_h=0,tw_end_h=20/3600,planned_service_seconds=10),
        ),'fixture','unit test')
        # Greedy drives to A first (1s) but would miss B's deadline.
        self.matrix=TravelMatrix(('D','A','B'),[[0,1,10],[1,0,10],[10,30,0]],'fixture','toy')

    @unittest.skipUnless(HAS_ORTOOLS,'optional OR-Tools dependency')
    def test_finds_feasible_order_when_fastest_drive_would_be_late(self):
        report=solve_time_windows(self.manifest,self.matrix,time_limit_seconds=1)
        self.assertEqual(report['status'],'feasible')
        self.assertEqual(report['sequence'],['D','B','A'])
        self.assertTrue(report['schedule']['window_feasible'])
        self.assertEqual(report['schedule']['drive_seconds'],40)
        # The planner and traffic-stabilization path share this exact value.
        self.assertEqual(report['drive_seconds'],40)
        self.assertTrue(report['enforce_windows'])
        from src.simulation.predictor import stabilize_plan
        stable = stabilize_plan(self.manifest,self.matrix,report,None,True,
                                {'Vehicle 1':report['sequence']})
        self.assertEqual(stable['drive_seconds'],stable['schedule']['drive_seconds'])
        self.assertEqual(stable['sequence'],report['sequence'])

    @unittest.skipUnless(HAS_ORTOOLS,'optional OR-Tools dependency')
    def test_impossible_deadline_reports_no_solution_not_claiming_proof(self):
        a,b=self.manifest.stops
        report=solve_time_windows(replace(self.manifest,stops=(a,replace(b,tw_end_h=2/3600))),self.matrix,time_limit_seconds=1)
        self.assertEqual(report['status'],'no_solution_found')
        self.assertNotIn('sequence',report)

    def test_unknown_service_and_windows_fail_without_solver(self):
        a,b=self.manifest.stops
        with self.assertRaisesRegex(ValueError,'Missing planned service'):
            solve_time_windows(replace(self.manifest,stops=(replace(a,planned_service_seconds=None),b)),self.matrix)
        with self.assertRaisesRegex(ValueError,'Unknown delivery window'):
            solve_time_windows(replace(self.manifest,stops=(a,replace(b,tw_start_h=None,tw_end_h=None))),self.matrix)
