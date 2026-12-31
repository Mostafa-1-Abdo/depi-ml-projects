import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import numpy as np

from src.localization.adapters import (adapt_amazon_matrix, adapt_amazon_route,
                                       load_manifest_csv, load_matrix_csv, read_json_route,
                                       _stream_keyed_json)
from src.localization.audit import audit_manifests
from src.localization.depots import DEPOT_COORDS, legacy_depots, load_depots
from src.localization.schema import Depot, RouteManifest, Stop, TravelMatrix

ROOT = Path(__file__).resolve().parents[1]


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.depot = Depot("EG-TEST", 30.0, 31.0, "fixture", "D")
        self.stop = Stop("A", 30.01, 31.02, packages=2, volume_cm3=100, max_pkg_volume_cm3=80)
        self.route = RouteManifest("fixture", self.depot, (self.stop,), "fixture", "unit tests")

    def test_manifest_round_trip(self):
        data = json.loads(json.dumps(self.route.to_dict()))
        self.assertEqual(RouteManifest.from_dict(data), self.route)
        self.assertEqual(self.route.node_ids, ("D", "A"))

    def test_reject_bad_coordinates_volumes_and_counts(self):
        cases = [
            {"lat": 100}, {"lng": float("nan")}, {"packages": 1.5},
            {"packages": -1}, {"volume_cm3": 50, "max_pkg_volume_cm3": 80},
            {"packages": 0, "volume_cm3": 100},
            {"planned_service_seconds": -1}, {"observed_service_seconds": float("inf")},
        ]
        for changes in cases:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replace(self.stop, **changes)

    def test_window_bounds_and_missing_labels(self):
        self.assertIsNone(self.stop.planned_service_seconds)
        self.assertIsNone(self.stop.observed_service_seconds)
        self.assertIsNone(self.stop.tw_start_h)
        with self.assertRaises(ValueError):
            replace(self.stop, has_time_window=True, tw_start_h=1, tw_end_h=1)
        with self.assertRaises(ValueError):
            replace(self.stop, tw_start_h=1, tw_end_h=2)
        good = replace(self.stop, has_time_window=True, tw_start_h=-1, tw_end_h=2)
        self.assertEqual(good.tw_start_h, -1)

    def test_duplicate_stop_or_depot_ids_and_invalid_driver_order(self):
        for stops in ((self.stop, self.stop), (replace(self.stop, stop_id="D"),)):
            with self.assertRaises(ValueError):
                replace(self.route, stops=stops)
        for order in (("A", "D"), ("D",), ("D", "D")):
            with self.assertRaises(ValueError):
                replace(self.route, driver_order=order)

    def test_matrix_aligns_by_id_not_position(self):
        matrix = TravelMatrix(("A", "D"), [[0, 3], [11, 0]], "fixture", "costs")
        aligned = matrix.aligned(self.route.node_ids)
        np.testing.assert_array_equal(aligned.values, [[0, 11], [3, 0]])
        self.assertFalse(aligned.values.flags.writeable)
        np.testing.assert_array_equal(matrix.values, [[0, 3], [11, 0]])
        np.testing.assert_array_equal(TravelMatrix.from_dict(matrix.to_dict()).values, matrix.values)

    def test_matrix_rejects_bad_shape_missing_and_negative(self):
        for data in ([[0]], [[0, None], [1, 0]], [[0, -1], [3, 0]], [[1, 5], [6, 0]], [[0, np.inf], [1, 0]]):
            with self.subTest(data=data), self.assertRaises(ValueError):
                TravelMatrix(self.route.node_ids, data, "fixture", "costs")
        with self.assertRaises(ValueError):
            TravelMatrix(("D", "D"), [[0, 1], [2, 0]], "fixture", "costs")
        with self.assertRaises(ValueError):
            TravelMatrix(("D", "Q"), [[0, 1], [2, 0]], "fixture", "costs").aligned(self.route.node_ids)

    def test_policy_input_excludes_service_labels_and_driver_order(self):
        matrix = TravelMatrix(self.route.node_ids, [[0, 10], [8, 0]], "fixture", "costs")
        one = replace(self.route, driver_order=("D", "A"), stops=(replace(self.stop, planned_service_seconds=5, observed_service_seconds=12),))
        two = replace(one, stops=(replace(self.stop, planned_service_seconds=500, observed_service_seconds=800),))
        a, b = one.policy_input(matrix), two.policy_input(matrix)
        self.assertEqual(set(a), {"n", "lat", "lng", "packages", "volume", "maxvol", "zone_raw", "has_tw", "tw_start_h", "tw_end_h", "M"})
        for key in a:
            np.testing.assert_array_equal(a[key], b[key])
        with self.assertRaisesRegex(ValueError, "PPO requires package features"):
            replace(one, stops=(replace(self.stop, packages=None),)).policy_input(matrix)

    def test_legacy_depot_vocabulary_unchanged_and_custom_registry_separate(self):
        self.assertEqual(len(DEPOT_COORDS), 17)
        self.assertEqual(DEPOT_COORDS["DLA7"], (33.965477, -117.653303))
        self.assertEqual({key: (d.lat, d.lng) for key, d in legacy_depots().items()}, DEPOT_COORDS)
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "depots.json"
            p.write_text(json.dumps({"depots": [{"code": "EG-TEST", "region": "fixture", "lat": 30, "lng": 31}]}))
            self.assertEqual(set(load_depots(p)), {"EG-TEST"})
            self.assertNotIn("EG-TEST", DEPOT_COORDS)


class AdapterTests(unittest.TestCase):
    def test_amazon_style_csv_normalizes_without_fabricating_labels(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "legacy.csv"
            path.write_text("stop_id,lat,lng,station_code,departure_time,has_time_window\nA,33.96,-117.65,DLA7,15:45,1\n")
            manifest = load_manifest_csv(path, source_kind="amazon", source_name="fixture", split="evaluation")
            self.assertEqual(manifest.depot.code, "DLA7")
            self.assertEqual(manifest.departure_time, "15:45")
            self.assertIsNone(manifest.driver_order)
            self.assertIsNone(manifest.stops[0].planned_service_seconds)
            self.assertIsNone(manifest.stops[0].tw_start_h)

    def test_csv_accepts_custom_depot_and_missing_optional_features(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "route.csv"
            path.write_text("stop_id,lat,lng,station_code\nA,30,31,EG-TEST\n")
            depot = Depot("EG-TEST", 30, 31, "fixture")
            m = load_manifest_csv(path, source_kind="fixture", source_name="test", depots={"EG-TEST": depot})
            self.assertIsNone(m.stops[0].packages)
            with self.assertRaisesRegex(ValueError, "Conflicting"):
                load_manifest_csv(path, source_kind="fixture", source_name="test",
                                  depots={"EG-TEST": depot}, depot_code="DLA7")

    def test_matrix_csv_matches_rows_by_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "matrix.csv"
            path.write_text("node_id,D,A\nA,3,0\nD,0,5\n")
            m = load_matrix_csv(path, source_kind="fixture", source_name="test")
            self.assertEqual(m.node_ids, ("D", "A"))
            np.testing.assert_array_equal(m.values, [[0, 5], [3, 0]])

    def test_amazon_route_adapter_provenance_and_package_aggregation(self):
        route = {"station_code": "DLA3", "date_YYYY_MM_DD": "2018-01-01", "departure_time_utc": "11:30:00",
                 "stops": {"A": {"type": "Dropoff", "lat": 34.01, "lng": -118.1, "zone_id": "A-1.2A"},
                           "D": {"type": "Station", "lat": 34, "lng": -118.2},
                           "B": {"type": "Dropoff", "lat": 34.02, "lng": -118.2, "zone_id": float("nan")}}}
        pkg = {"A": {"p": {"dimensions": {"depth_cm": 2, "height_cm": 3, "width_cm": 4},
                            "planned_service_time_seconds": 20, "time_window": {"start_time_utc": "2018-01-01 12:00:00"}},
                     "q": {"dimensions": {"depth_cm": 1, "height_cm": 2, "width_cm": 3},
                           "planned_service_time_seconds": 30}},
               "B": {"r": {"dimensions": {"height_cm": 1}, "planned_service_time_seconds": float("nan")}}}
        sequence = {"actual": {"D": 0, "B": 1, "A": 2}}
        manifest = adapt_amazon_route("id", route, pkg, split="test", actual_sequence=sequence)
        self.assertEqual(manifest.node_ids, ("D", "A", "B"))
        self.assertEqual(manifest.driver_order, ("D", "B", "A"))
        self.assertEqual(manifest.departure_timezone, "UTC")
        self.assertEqual(manifest.stops[0].volume_cm3, 30)
        self.assertEqual(manifest.stops[0].planned_service_seconds, 50)
        self.assertTrue(manifest.stops[0].has_time_window)
        self.assertIsNone(manifest.stops[0].tw_start_h)
        self.assertIsNone(manifest.stops[1].volume_cm3)
        self.assertIsNone(manifest.stops[1].planned_service_seconds)

        data = {"D": {"A": 3, "B": 6}, "A": {"D": 2, "B": 1}, "B": {"D": 5, "A": 9}}
        matrix = adapt_amazon_matrix(manifest, data)
        self.assertEqual(matrix.source_kind, "provided")
        np.testing.assert_array_equal(matrix.values, [[0, 3, 6], [2, 0, 1], [5, 9, 0]])
        del data["A"]["B"]
        with self.assertRaises(ValueError):
            adapt_amazon_matrix(manifest, data)

    def test_streams_keyed_json_with_nan_and_unicode_across_chunks(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "records.json"
            path.write_text('{"route0": {"x": "long text ☀"}, "route1": {"label": NaN, "x": 12}}', encoding="utf-8")
            value = _stream_keyed_json(path, "route1", chunk_size=3)
            self.assertTrue(np.isnan(value["label"]))
            self.assertEqual(value["x"], 12)
            with self.assertRaises(KeyError):
                _stream_keyed_json(path, "missing", chunk_size=3)
            with patch("src.localization.adapters._SMALL_JSON_BYTES", 0):
                self.assertEqual(read_json_route(path, "route0")["x"], "long text ☀")

    def test_audit_flags_cross_split_duplicates_and_separates_label_types(self):
        route = RouteManifest("A", Depot("TEST", 0, 0, "fixture"),
                              (Stop("B", 0.01, 0.01, observed_service_seconds=3),),
                              "fixture", "one source", split="train")
        report = audit_manifests([route, replace(route, split="test")])
        self.assertEqual(report["delivery_stops"], 2)
        self.assertEqual(report["coverage_counts"]["stops_with_observed_service_label"], 2)
        self.assertEqual(report["coverage_counts"]["stops_with_planned_service_label"], 0)
        self.assertEqual(len(report["cross_split_identities"]), 1)


if __name__ == "__main__":
    unittest.main()
