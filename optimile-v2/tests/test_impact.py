import unittest
from copy import deepcopy
from src.routing.impact import estimate_impact

class ImpactTests(unittest.TestCase):
    def setUp(self):
        def rep(route_id,base,cand,ref_base,ref_cand):
            return {'schema_version':1,'route_id':route_id,'source_kind':'fixture','source_name':'tests','dataset_split':'test',
                    'objective_matrix':{'source_kind':'model_prediction','source_name':'predictions'},
                    'reference_matrix':{'source_kind':'fixture','source_name':'reference'},
                    'results':[{'method':'input_order','objective_drive_seconds':base,'reference_drive_seconds':ref_base},
                               {'method':'exact','objective_drive_seconds':cand,'reference_drive_seconds':ref_cand}]}
        self.reports=[rep('A',3600,1800,3600,2700),rep('B',3600,1800,1800,2700)]
        self.kw={'baseline_method':'input_order','candidate_method':'exact','currency':'EGP','avoidable_cost_per_drive_hour':120}

    def test_prefers_reference_and_negative_not_hidden(self):
        result=estimate_impact(self.reports,**self.kw)['cohorts'][0]
        self.assertEqual(result['score_basis'],'reference')
        self.assertEqual(result['improved_route_count'],1)
        self.assertEqual(result['worse_route_count'],1)
        self.assertEqual(result['routes'][0]['scenario_value'],30)
        self.assertEqual(result['routes'][1]['scenario_value'],-30)
        self.assertEqual(result['sample_scenario_value'],0)
        self.assertIsNone(result['extrapolated_scenario_value_per_period'])

    def test_objective_extrapolation_explicit(self):
        row=estimate_impact(self.reports,**self.kw,scoring='objective',runs_per_period=100)['cohorts'][0]
        self.assertEqual(row['drive_time_saving_pct'],50)
        self.assertEqual(row['extrapolated_scenario_value_per_period'],6000)

    def test_mixed_cohorts_not_extrapolated_or_combined(self):
        reports=deepcopy(self.reports);reports[1]['reference_matrix']=None
        self.assertEqual(len(estimate_impact(reports,**self.kw)['cohorts']),2)
        with self.assertRaises(ValueError):
            estimate_impact(reports,**self.kw,runs_per_period=100)
        with self.assertRaises(ValueError):
            estimate_impact(reports,**self.kw,scoring='reference')

    def test_invalid_or_missing_inputs(self):
        for bad in ([],[self.reports[0],self.reports[0]]):
            with self.assertRaises(ValueError):
                estimate_impact(bad,**self.kw)
        report=deepcopy(self.reports[0]);report['results'][1]['reference_drive_seconds']=None
        with self.assertRaises(ValueError):
            estimate_impact([report],**self.kw)
        with self.assertRaises(ValueError):
            estimate_impact(self.reports,**{**self.kw,'avoidable_cost_per_drive_hour':-1})
