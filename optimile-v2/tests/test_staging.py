import csv
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import numpy as np

from src.localization.schema import Depot, RouteManifest, Stop, TravelMatrix
from src.localization.staging import export_staging
from src.routing.matrix_metrics import matrix_difference


class StagingTests(unittest.TestCase):
    def setUp(self):
        self.route = RouteManifest(
            "sim-unit", Depot("SIM", 0, 0, "fixture", "D"),
            (Stop("A", .01, .02, planned_service_seconds=15),
             Stop("B", .02, .03, observed_service_seconds=20),
             Stop("C", .03, .02, planned_service_seconds=0, observed_service_seconds=30)),
            "simulation", "unit-test simulation", split="train", driver_order=("D", "B", "A", "C")
        )
        self.matrix = TravelMatrix(self.route.node_ids, [[0, 9, 8, 4], [3, 0, 6, 2], [7, 2, 0, 5], [3, 6, 7, 0]],
                                   "simulation", "unit-test costs")

    @staticmethod
    def write(path, data):
        path.write_text(json.dumps(data), encoding="utf-8")

    @staticmethod
    def read_rows(path):
        with path.open(newline="", encoding="utf-8") as handle:
            return list(csv.DictReader(handle))

    def test_staging_separates_labels_and_keeps_train_driver_edges(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write(root / "train.json", self.route.to_dict())
            self.write(root / "val.json", replace(self.route, route_id="val-route", split="val").to_dict())
            self.write(root / "matrix.json", self.matrix.to_dict())
            self.write(root / "cases.json", [
                {"manifest": "train.json", "matrix": "matrix.json"},
                {"manifest": "val.json", "matrix": "matrix.json"}
            ])
            result = export_staging(root / "cases.json", root / "output", max_pairs_per_origin=1)
            rows = self.read_rows(root / "output/travel_pairs.csv")
            self.assertEqual(result["counts"]["travel_pairs_val"], 12)
            train = [r for r in rows if r["split"] == "train"]
            self.assertLessEqual(len(train), 7)
            self.assertTrue({("D", "B"), ("B", "A"), ("A", "C")} <=
                            {(r["from_stop_id"], r["to_stop_id"]) for r in train})
            planned = self.read_rows(root / "output/planned_service_stops.csv")
            observed = self.read_rows(root / "output/observed_service_stops.csv")
            self.assertEqual({r["stop_id"] for r in planned}, {"A", "C"})
            self.assertEqual({r["stop_id"] for r in observed}, {"B", "C"})
            self.assertEqual(len(planned), 4)
            self.assertEqual(len(observed), 4)
            with self.assertRaises(FileExistsError):
                export_staging(root / "cases.json", root / "output")

    def test_sparse_edges_preserve_only_provided_labels(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write(root / "route.json", self.route.to_dict())
            self.write(root / "cases.json", [{"manifest": "route.json", "legs": "legs.csv"}])
            (root / "legs.csv").write_text(
                "from_stop_id,to_stop_id,travel_time_seconds,source_kind,source_name\n"
                "D,B,8,observed,unit-test record\nB,A,3,observed,unit-test record\n")
            result = export_staging(root / "cases.json", root / "output")
            self.assertEqual(result["counts"]["travel_pairs_train"], 2)
            self.assertEqual(result["travel_label_sources"], {"observed": 2})

    def test_reject_evaluation_duplicate_fixture_and_prediction_targets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write(root / "matrix.json", self.matrix.to_dict())
            case = {"manifest": "route.json", "matrix": "matrix.json"}
            self.write(root / "cases.json", [case])
            for changes in ({"split": "evaluation"}, {"split": "unspecified"}, {"source_kind": "fixture"}):
                self.write(root / "route.json", replace(self.route, **changes).to_dict())
                with self.assertRaises(ValueError):
                    export_staging(root / "cases.json", root / "output")
                self.assertFalse((root / "output").exists())
            self.write(root / "route.json", self.route.to_dict())
            self.write(root / "matrix.json", replace(self.matrix, source_kind="model_prediction").to_dict())
            with self.assertRaisesRegex(ValueError, "not a permitted training label"):
                export_staging(root / "cases.json", root / "output")
            self.write(root / "matrix.json", self.matrix.to_dict())
            self.write(root / "cases.json", [case, case])
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                export_staging(root / "cases.json", root / "output")
            self.assertFalse(any(root.glob(".optimile-stage-*")))

    def test_matrix_difference_excludes_diagonal_and_aligns_ids(self):
        objective = TravelMatrix(("D", "A"), [[0, 5], [7, 0]], "fixture", "candidate")
        reference = TravelMatrix(("A", "D"), [[0, 3], [1, 0]], "fixture", "reference")
        result = matrix_difference(objective, reference)
        self.assertEqual(result["directed_edge_count"], 2)
        self.assertEqual(result["mae_seconds"], 4)
        self.assertEqual(result["rmse_seconds"], 4)
        self.assertEqual(result["mean_signed_error_seconds"], 4)
        self.assertEqual(result["r2_against_reference"], -15)



if __name__ == "__main__":
    unittest.main()
