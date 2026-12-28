import importlib.util
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

HAS_TORCH = importlib.util.find_spec("torch") is not None


@unittest.skipUnless(HAS_TORCH, "Full inference tests require the pinned PyTorch serving dependency.")
class InferenceTests(unittest.TestCase):
    def setUp(self):
        self.route = {
            "n": 4, "station": "DLA3", "node_ids": ["DEPOT", "S1", "S2", "S3"],
            "lat": [34.0, 34.01, 34.02, 34.03], "lng": [-118.0, -118.01, -118.02, -118.03],
            "zone_raw": ["", "A-1.1A", "A-1.1A", "A-2.1B"], "packages": [0, 1, 2, 1],
            "volume": [0, 100, 200, 100], "maxvol": [0, 100, 100, 100],
            "has_tw": [0, 0, 0, 0], "tw_start_h": [0, 0, 0, 0], "tw_end_h": [0, 0, 0, 0],
        }
        self.matrix = np.array(
            [[0, 30, 4, 50], [20, 0, 8, 2], [5, 1, 0, 45], [40, 3, 40, 0]], dtype=np.float32
        )
        self.paths = SimpleNamespace(
            artifacts_tier1_dir=Path("tier1"), artifacts_tier2_dir=Path("tier2"),
            artifacts_tier3_dir=Path("tier3"),
        )

    def test_service_time_isolation_and_schedule(self):
        from src.inference import tier_integration

        orders_seen = []

        def optimizer(route, **kwargs):
            np.testing.assert_array_equal(route["M"], self.matrix)
            self.assertNotIn("service_times", route)
            self.assertNotIn("service", route)
            orders_seen.append(route["M"].copy())
            return {"sequence": [0, 2, 1, 3]}

        with (
            patch.object(tier_integration, "predict_matrix_from_artifacts", return_value=self.matrix),
            patch.object(tier_integration, "predict_service_times_from_artifacts",
                         side_effect=[np.array([99, 1, 2, 3]), np.array([99, 10, 20, 30])]),
            patch.object(tier_integration, "predict_route_order", side_effect=optimizer),
        ):
            first = tier_integration.predict_integrated_route(self.route, paths=self.paths)
            second = tier_integration.predict_integrated_route(self.route, paths=self.paths)
        self.assertEqual(len(orders_seen), 2)
        self.assertEqual(first["sequence"], second["sequence"])
        self.assertEqual(first["drive_time_seconds"], 7)
        self.assertEqual(first["service_time_seconds"], 6)
        self.assertEqual(second["service_time_seconds"], 60)
        self.assertEqual(first["total_time_seconds"], 13)
        self.assertEqual(second["total_time_seconds"], 67)
        self.assertEqual(first["itinerary"][-1]["etd_seconds"], 13)
        self.assertEqual(second["itinerary"][-1]["etd_seconds"], 67)

    def test_local_search_preserves_open_route_and_does_not_increase_cost(self):
        from src.inference.tier3_inference import improve_2opt_oropt_open_asym, tour_cost_raw

        initial = [0, 1, 2, 3]
        improved, cost = improve_2opt_oropt_open_asym(initial, self.matrix)
        self.assertEqual(improved[0], 0)
        self.assertEqual(sorted(improved), initial)
        self.assertLessEqual(cost, tour_cost_raw(initial, self.matrix))
        self.assertAlmostEqual(cost, tour_cost_raw(improved, self.matrix))

    def test_reject_invalid_route_sequence(self):
        from src.inference import tier_integration

        with (
            patch.object(tier_integration, "predict_matrix_from_artifacts", return_value=self.matrix),
            patch.object(tier_integration, "predict_service_times_from_artifacts", return_value=np.zeros(4)),
            patch.object(tier_integration, "predict_route_order", return_value={"sequence": [0, 1, 1, 3]}),
        ):
            with self.assertRaisesRegex(RuntimeError, "invalid route sequence"):
                tier_integration.predict_integrated_route(self.route, paths=self.paths)


if __name__ == "__main__":
    unittest.main()
