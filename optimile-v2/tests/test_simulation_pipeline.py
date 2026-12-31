"""Small synthetic fixtures verify feature/inference contracts without model downloads."""

import json, tempfile, unittest
from pathlib import Path
import numpy as np

try:
    import joblib
    from sklearn.dummy import DummyRegressor
    from src.simulation.features import (
        read_cases,
        tier1_features,
        tier2_features,
        TIER1_FEATURES,
        TIER2_FEATURES,
    )
    from src.simulation.predictor import predict_route
    from src.simulation.map_paths import route_lines, road_matrix_for_manifest
    from src.simulation.generate import generate_dataset
    from src.localization.schema import TravelMatrix

    DEPS = True
except ImportError:
    DEPS = False


@unittest.skipUnless(DEPS, "Optional V2 simulation training dependencies required")
class V2PipelineTests(unittest.TestCase):
    def test_feature_contract_inference_and_geometry(self):
        coords = np.array(
            [(30 + i * 0.005, 31 + j * 0.005) for i in range(6) for j in range(6)]
        )
        edges = [
            (i, j)
            for i in range(len(coords))
            for j in range(len(coords))
            if 0 < np.linalg.norm(coords[i] - coords[j]) < 0.0051
        ]
        graph = {
            "coords": coords,
            "rows": np.array([i for i, j in edges]),
            "cols": np.array([j for i, j in edges]),
            "base_seconds": np.full(len(edges), 90.0),
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dataset = root / "data" / "egypt_sim_pilot"
            dataset.parent.mkdir()
            generate_dataset(
                graph,
                dataset,
                routes=16,
                min_stops=3,
                max_stops=5,
                seed=4,
                osm_source="unit fixture",
            )
            _, cases = read_cases(dataset)
            m, base, ref = next(c for c in cases if c[0].split == "test")
            a, i, j = tier1_features(m, base)
            b = tier2_features(m)
            self.assertEqual(list(a.columns), TIER1_FEATURES)
            self.assertEqual(list(b.columns), TIER2_FEATURES)
            self.assertEqual(len(a), len(m.node_ids) * (len(m.node_ids) - 1))
            self.assertEqual(len(b), len(m.stops))
            self.assertNotIn("observed_service_seconds", b.columns)
            with self.assertRaises(ValueError):
                tier1_features(m, ref)
            art = root / "artifacts"
            for name, features, x in [
                ("tier1", TIER1_FEATURES, a),
                ("tier2", TIER2_FEATURES, b),
            ]:
                dest = art / name
                dest.mkdir(parents=True)
                model = DummyRegressor(strategy="constant", constant=120).fit(
                    x, np.full(len(x), 120.0)
                )
                joblib.dump(
                    {
                        "model": model,
                        "tier": name,
                        "source_kind": "simulation",
                        "feature_cols": features,
                        "model_name": "fixture",
                    },
                    dest / "best_model.joblib",
                )
            (art / "tier3").mkdir()
            (art / "tier3" / "best_strategy.json").write_text(
                json.dumps(
                    {"source_kind": "simulation", "selected_method": "nearest_neighbor"}
                )
            )
            p = predict_route(m, base, art)
            self.assertEqual(p["status"], "feasible")
            self.assertEqual(set(p["plan"]["sequence"]), set(m.node_ids))
            self.assertEqual(len(p["plan"]["sequence"]), len(m.node_ids))
            mat = TravelMatrix.from_dict(p["predicted_matrix"])
            self.assertEqual(mat.source_kind, "model_prediction")
            self.assertTrue(np.allclose(np.diag(mat.values), 0))
            geo = route_lines(
                graph, m, [("Vehicle 1", p["plan"]["sequence"], "#23d5b4")]
            )
            self.assertEqual(len(geo["paths"]), 1)
            self.assertGreater(len(geo["paths"][0]["path"]), 1)
            path = geo["paths"][0]
            boundaries = path["stop_path_indices"]
            self.assertEqual([b["stop_id"] for b in boundaries], p["plan"]["sequence"][1:])
            indices = [b["path_index"] for b in boundaries]
            self.assertEqual(indices, sorted(indices))
            self.assertEqual(indices[-1], len(path["path"]) - 1)
            matrix = road_matrix_for_manifest(graph, m)
            self.assertEqual(matrix.source_kind, "road_network_estimate")
            self.assertTrue(np.allclose(matrix.values, base.values))
            import importlib.util

            if importlib.util.find_spec("ortools"):
                fleet = predict_route(
                    m,
                    base,
                    art,
                    vehicles=[
                        {"vehicle_id": "Van A", "capacity_cm3": 1e6},
                        {"vehicle_id": "Van B", "capacity_cm3": 1e6},
                    ],
                )
                self.assertEqual(fleet["status"], "feasible")
                assigned = [
                    s
                    for v in fleet["plan"]["vehicle_routes"]
                    if v["used"]
                    for s in v["diagnostic_schedule"]["stops"]
                ]
                self.assertEqual(
                    {s["stop_id"] for s in assigned}, {s.stop_id for s in m.stops}
                )
                from fastapi.testclient import TestClient
                from unittest.mock import patch
                from src.serving.v2_api import app
                import gzip

                np.savez_compressed(
                    dataset.parent / "cairo_osm_road_graph_odbl.npz", **graph
                )
                (dataset.parent / "cairo_basemap.json.gz").write_bytes(
                    gzip.compress(b'{"schema_version":1,"labels":[]}')
                )
                with patch.dict(
                    "os.environ",
                    {
                        "OPTIMILE_V2_ARTIFACTS": str(art),
                        "OPTIMILE_V2_DATA": str(dataset.parent),
                    },
                ):
                    client = TestClient(app)
                    self.assertTrue(client.get("/health").json()["ready"])
                    product_catalog = client.get("/api/v2/dispatch/catalog").json()
                    self.assertNotIn("metadata", product_catalog)
                    self.assertTrue(
                        all("split" not in route for route in product_catalog["routes"])
                    )
                    self.assertEqual(
                        client.get("/api/v2/basemap").json()["schema_version"], 1
                    )
                    preview = client.get(f"/api/v2/dispatch/preview/{m.route_id}")
                    self.assertEqual(preview.status_code, 200)
                    pd = preview.json()
                    self.assertEqual(pd["status"], "preview")
                    self.assertEqual(pd["routes"], [])
                    self.assertEqual(pd["map"]["paths"], [])
                    self.assertEqual(len(pd["stops"]), len(m.stops) + 1)
                    self.assertNotIn("plan", pd)
                    self.assertTrue(all("order" not in stop for stop in pd["stops"]))
                    route = client.post(
                        "/api/v2/plan",
                        json={
                            "route_id": m.route_id,
                            "vehicle_count": 2,
                            "vehicle_capacities_cm3": [1000000, 500000],
                        },
                    )
                    self.assertEqual(route.status_code, 200)
                    plan = route.json()
                    self.assertEqual(plan["departure_time"], m.departure_time)
                    self.assertNotIn("tier1_model", plan)
                    self.assertNotIn("tier2_model", plan)
                    self.assertNotIn("tier3_method", plan)
                    self.assertEqual(
                        [v["capacity_cm3"] for v in plan["plan"]["vehicle_routes"]],
                        [1000000.0, 500000.0],
                    )
                    failure = client.post(
                        "/api/v2/plan",
                        json={
                            "route_id": m.route_id,
                            "vehicle_count": 2,
                            "vehicle_capacities_cm3": [1],
                        },
                    )
                    self.assertEqual(failure.status_code, 422)
                    cap = client.post(
                        "/api/v2/plan", json={"route_id": m.route_id, "capacity_cm3": 1}
                    ).json()
                    self.assertEqual(cap["status"], "no_solution_found")
                    self.assertIn("Delivery volume needs", cap["plan"]["reason"])
                    self.assertIn("0.001 L", cap["plan"]["reason"])
                    automatic = client.post(
                        "/api/v2/plan",
                        json={"route_id": m.route_id, "vehicle_count": 3},
                    )
                    self.assertEqual(automatic.status_code, 200)
                    self.assertEqual(automatic.json()["status"], "feasible")
                    self.assertEqual(
                        sum(len(r["sequence"]) - 1 for r in automatic.json()["routes"]),
                        len(m.stops),
                    )
                    template = client.get("/api/v2/template")
                    custom_preview = client.post(
                        "/api/v2/dispatch/custom-preview",
                        json={
                            "stops_csv": template.text,
                            "depot_lat": float(template.headers["x-depot-lat"]),
                            "depot_lng": float(template.headers["x-depot-lng"]),
                            "departure_date": template.headers["x-departure-date"],
                            "departure_time": template.headers["x-departure-time"],
                        },
                    )
                    self.assertEqual(custom_preview.status_code, 200)
                    self.assertEqual(custom_preview.json()["input_kind"], "other")
                    self.assertEqual(custom_preview.json()["routes"], [])
                    custom = client.post(
                        "/api/v2/custom-plan",
                        json={
                            "stops_csv": template.text,
                            "depot_lat": float(template.headers["x-depot-lat"]),
                            "depot_lng": float(template.headers["x-depot-lng"]),
                            "departure_date": template.headers["x-departure-date"],
                            "departure_time": template.headers["x-departure-time"],
                        },
                    )
                    self.assertEqual(custom.status_code, 200)
                    self.assertIsNone(
                        custom.json()["simulated_reference_drive_seconds"]
                    )
                    self.assertEqual(custom.json()["input_kind"], "other")
            from dataclasses import replace

            invalid = replace(m, depot=replace(m.depot, lat=29))
            with self.assertRaisesRegex(
                ValueError, "outside supported|Outside supported"
            ):
                road_matrix_for_manifest(graph, invalid)

    def test_local_frontend_and_missing_artifacts(self):
        from fastapi.testclient import TestClient
        from unittest.mock import patch
        from src.serving.v2_api import app

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(
                "os.environ", {"OPTIMILE_V2_ARTIFACTS": tmp, "OPTIMILE_V2_DATA": tmp}
            ),
        ):
            c = TestClient(app)
            self.assertEqual(c.get("/").status_code, 200)
            for appearance in ("light", "dark"):
                logo = c.get(f"/brand/logo-{appearance}.png")
                self.assertEqual(logo.status_code, 200)
                self.assertEqual(logo.headers["content-type"], "image/png")
            self.assertEqual(c.get("/brand/logo.gif").status_code, 200)
            self.assertEqual(c.get("/brand/logo-invalid.png").status_code, 404)
            self.assertEqual(c.get("/research").status_code, 200)
            self.assertIn("Model laboratory", c.get("/research").text)
            self.assertNotIn("Model laboratory", c.get("/").text)
            self.assertNotIn("PPO", c.get("/").text)
            self.assertEqual(
                c.get("/static/v2/vendor/leaflet/leaflet.js").status_code, 200
            )
            self.assertEqual(c.get("/static/v2/map.js").status_code, 200)
            self.assertEqual(c.get("/static/v2/saved.js").status_code, 200)
            self.assertEqual(c.get("/api/v2/basemap").status_code, 404)
            self.assertIn("OptiMile", c.get("/").text)
            self.assertEqual(c.get("/static/v2/app.js").status_code, 200)
            self.assertFalse(c.get("/health").json()["ready"])
            self.assertEqual(c.get("/api/v2/catalog").status_code, 503)
            self.assertEqual(
                c.post("/api/v2/plan", json={"route_id": "test"}).status_code, 503
            )
