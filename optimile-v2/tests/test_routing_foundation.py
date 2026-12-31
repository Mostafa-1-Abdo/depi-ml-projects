import importlib.util
import itertools
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import numpy as np

from src.localization.__main__ import main
from src.localization.schema import RouteManifest, TravelMatrix
from src.routing.algorithms import (exact_open_route, nearest_neighbor, ortools_open_route,
                                    validate_sequence)
from src.routing.batch import aggregate_benchmarks, aggregate_matrix_differences
from src.routing.benchmark import benchmark_route
from src.routing.local_search import improve_2opt_oropt_open_asym, tour_cost_raw

FIXTURES = Path(__file__).resolve().parents[1] / "examples/localization"


class RoutingTests(unittest.TestCase):
    def setUp(self):
        self.manifest = RouteManifest.from_dict(json.loads((FIXTURES / "fixture_route.json").read_text(encoding="utf-8")))
        self.matrix = TravelMatrix.from_dict(json.loads((FIXTURES / "fixture_matrix.json").read_text(encoding="utf-8")))
        self.reference = TravelMatrix.from_dict(json.loads((FIXTURES / "fixture_reference.json").read_text(encoding="utf-8")))

    def test_exact_matches_brute_force_asymmetric_open_path(self):
        rng = np.random.default_rng(42)
        for n in range(2, 8):
            matrix = rng.integers(1, 100, size=(n, n)).astype(float)
            np.fill_diagonal(matrix, 0)
            actual = validate_sequence(exact_open_route(matrix), n)
            best = min(tour_cost_raw([0, *perm], matrix) for perm in itertools.permutations(range(1, n)))
            self.assertEqual(tour_cost_raw(actual, matrix), best)
        with self.assertRaisesRegex(ValueError, "limited"):
            exact_open_route(np.zeros((13, 13)))

    def test_local_search_keeps_valid_open_path_and_nonincreasing_cost(self):
        rng = np.random.default_rng(3)
        for n in (4, 6, 12, 25):
            matrix = rng.integers(1, 500, size=(n, n)).astype(float)
            np.fill_diagonal(matrix, 0)
            initial = nearest_neighbor(matrix)
            optimized, cost = improve_2opt_oropt_open_asym(initial, matrix)
            self.assertEqual(validate_sequence(optimized, n), optimized)
            self.assertLessEqual(cost, tour_cost_raw(initial, matrix))
            self.assertEqual(cost, tour_cost_raw(optimized, matrix))

    def test_reference_recost_uses_same_method_on_same_reference(self):
        report = benchmark_route(self.manifest, self.matrix, reference_matrix=self.reference, methods=["exact"])
        score = report["results"][0]
        self.assertEqual(score["objective_drive_seconds"], 12)
        self.assertEqual(score["reference_drive_seconds"], 87)
        self.assertEqual(score["reference_optimized_drive_seconds"], 12)
        self.assertEqual(score["reference_gap_pct"], 625)
        self.assertEqual(report["reference_matrix"]["source_kind"], "fixture")
        self.assertEqual(score["planned_service_seconds"], 115)
        first, second = score["sequence"], score["reference_optimized_sequence"]
        self.assertNotEqual(first, second)

    def test_service_labels_never_influence_ordering_and_missing_stays_missing(self):
        first = benchmark_route(self.manifest, self.matrix, methods=["exact"])["results"][0]
        changed = replace(self.manifest, stops=tuple(replace(s, planned_service_seconds=9000) for s in self.manifest.stops))
        second = benchmark_route(changed, self.matrix, methods=["exact"])["results"][0]
        self.assertEqual(first["sequence"], second["sequence"])
        self.assertEqual(first["objective_drive_seconds"], second["objective_drive_seconds"])
        self.assertNotEqual(first["objective_total_with_planned_service_seconds"],
                            second["objective_total_with_planned_service_seconds"])
        unknown = replace(self.manifest, driver_order=None, stops=tuple(replace(s, planned_service_seconds=None) for s in self.manifest.stops))
        row = benchmark_route(unknown, self.matrix, methods=["exact"])["results"][0]
        self.assertIsNone(row["planned_service_seconds"])
        self.assertIsNone(row["objective_saving_vs_driver_pct"])
        self.assertNotIn("reference_drive_seconds", row)

    def test_zero_reference_gap_denom_is_not_fabricated(self):
        zeros = TravelMatrix(self.manifest.node_ids, np.zeros((5, 5)), "fixture", "zero-cost case")
        result = benchmark_route(self.manifest, self.matrix, reference_matrix=zeros, methods=["exact"])["results"][0]
        self.assertIsNone(result["reference_gap_pct"])
        self.assertIsNone(result["reference_saving_vs_driver_pct"])

    def test_batch_separates_source_and_split_and_rejects_duplicates(self):
        report = benchmark_route(self.manifest, self.matrix, reference_matrix=self.reference, methods=["exact"])
        report2 = benchmark_route(replace(self.manifest, route_id="second"), self.matrix, reference_matrix=self.reference, methods=["exact"])
        report3 = benchmark_route(replace(self.manifest, route_id="third", split="test"), self.matrix, methods=["exact"])
        groups = aggregate_benchmarks([report, report2, report3])
        self.assertEqual(len(groups), 2)
        self.assertEqual(groups[0]["route_count"], 2)
        self.assertEqual(groups[0]["route_means"]["reference_gap_pct"], {"mean": 625.0, "route_count": 2})
        self.assertEqual(groups[1]["route_means"]["reference_gap_pct"], {"mean": None, "route_count": 0})
        matrix_groups = aggregate_matrix_differences([report, report2, report3])
        self.assertEqual(len(matrix_groups), 1)
        self.assertEqual(matrix_groups[0]["directed_edge_count"], 40)
        self.assertAlmostEqual(matrix_groups[0]["pooled_edge_mae_seconds"], report["matrix_difference"]["mae_seconds"])
        self.assertEqual(report["manifest_sha256"], benchmark_route(self.manifest, self.matrix, methods=["exact"])["manifest_sha256"])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            aggregate_benchmarks([report, report])

    def test_cli_writes_and_refuses_to_overwrite_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "report.json"
            args = ["benchmark-batch", "--cases", str(FIXTURES / "fixture_cases.json"),
                    "--methods", "exact", "--out", str(out)]
            self.assertEqual(main(args), 0)
            self.assertEqual(json.loads(out.read_text())["route_count"], 1)
            self.assertEqual(main(args), 2)

    def test_ppo_requires_explicit_artifacts(self):
        with self.assertRaisesRegex(ValueError, "trusted artifacts"):
            benchmark_route(self.manifest, self.matrix, methods=["ppo"])

    @unittest.skipUnless(importlib.util.find_spec("ortools") is not None, "Optional OR-Tools dependency.")
    def test_ortools_route_is_open_and_valid(self):
        seq = ortools_open_route(self.matrix.values, time_limit_seconds=1)
        self.assertEqual(validate_sequence(seq, 5), seq)
        self.assertLessEqual(tour_cost_raw(seq, self.matrix.values),
                             tour_cost_raw(list(range(5)), self.matrix.values))


if __name__ == "__main__":
    unittest.main()
