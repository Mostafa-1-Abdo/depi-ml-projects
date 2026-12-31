"""Recovery tokens are bounded, signed, and preserve exact completed stops."""
import os
import tempfile
import unittest
from pathlib import Path
from copy import deepcopy
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.serving.dispatch_checkpoint import CheckpointCodec, TOKEN_TTL
from src.serving.dynamic_api import register_dynamic_routes
from src.simulation.dynamic import start, dispatch_seed
from test_dynamic_dispatch import fixture_manifest, graph_fixture, DynamicTests


class CheckpointCodecTests(unittest.TestCase):
    def test_key_survives_process_and_drops_provider_edge_data(self):
        m = fixture_manifest()
        state = start(dispatch_seed(m, [3000], [
            ("Vehicle 1", [m.depot.node_id, "a", "b"], "#000")], False))
        state["traffic"] = {"source": "tomtom", "private_provider_edge_weights": [99]}
        item = {"state": state, "result": {"revision": 0}, "auto_live": True}
        now = [1_000.]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "signing-key"
            codec = CheckpointCodec(path, clock=lambda: now[0])
            checkpoint = codec.issue("sid", item)
            self.assertTrue(codec.persistent)
            self.assertEqual(path.stat().st_size, 32)
            other = CheckpointCodec(path, clock=lambda: now[0])
            payload = other.restore(checkpoint)
            self.assertEqual(payload["state"]["manifest"], m)
            self.assertEqual(payload["state"]["traffic"], {"source": "static"})
            self.assertEqual(payload["state"]["orders"]["a"]["stop"], m.stops[0])
            with self.assertRaises(ValueError):
                other.restore(("B" if checkpoint[0] == "A" else "A") + checkpoint[1:])
            with self.assertRaises(ValueError):
                CheckpointCodec().restore(checkpoint)
            now[0] += TOKEN_TTL + 1
            with self.assertRaisesRegex(ValueError, "expired"):
                other.restore(checkpoint)


class OfflineRecoveryTests(DynamicTests):
    # Reuse the common lightweight fixture models from DynamicTests without
    # duplicating the parent suite in discovery. The test below restarts only
    # the API registry; no artifact or routing call may be needed to recover.
    def test_recover_exact_remaining_route_and_reject_wrong_next_stop(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {"OPTIMILE_TOMTOM_KEY": ""}):
            path = Path(folder) / "signing-key"
            def new_client():
                app = FastAPI()
                register_dynamic_routes(app, lambda: None, lambda: self.graph,
                                        checkpoint_key_path=lambda: path)
                return TestClient(app)
            with new_client() as c:
                response = c.post("/api/v2/dynamic/start", json={"seed": self.seed})
                self.assertEqual(response.status_code, 200, response.text)
                data = response.json()
                first, second = data["fleet"][0]["schedule"]
                sid = data["session_id"]
                endpoint = "/api/v2/dynamic/" + sid
                wrong = c.post(endpoint + "/event", json={"revision": 0, "kind": "complete",
                    "vehicle": "Vehicle 1", "stop_id": second["stop_id"]})
                self.assertEqual(wrong.status_code, 422)
                self.assertEqual(c.get(endpoint).json()["revision"], 0)
                first_applied = c.post(endpoint + "/event", json={"revision": 0, "kind": "complete",
                    "vehicle": "Vehicle 1", "stop_id": first["stop_id"]}).json()
                self.assertEqual(first_applied["revision"], 1)
            with new_client() as c, patch("src.simulation.dynamic.plan",
                                            side_effect=AssertionError("Recovery must not reoptimize")):
                self.assertEqual(c.get(endpoint).status_code, 404)
                recovered = c.post("/api/v2/dynamic/resume", json={"checkpoint": first_applied["checkpoint"]})
                self.assertEqual(recovered.status_code, 200, recovered.text)
                resumed = recovered.json()
                self.assertEqual(resumed["session_id"], sid)
                for field in ("fleet", "pending", "completed", "history", "map", "routes", "metrics"):
                    self.assertEqual(resumed[field], first_applied[field])
                old = c.post("/api/v2/dynamic/resume", json={"checkpoint": data["checkpoint"]}).json()
                self.assertEqual(old["revision"], 1)  # never overwrite existing newer state
                complete = c.post(endpoint + "/event", json={"revision": 1, "kind": "complete",
                    "vehicle": "Vehicle 1", "stop_id": second["stop_id"]})
                self.assertEqual(complete.status_code, 200, complete.text)
                done = complete.json()
                self.assertEqual(done["metrics"]["pending"], 0)
                self.assertEqual(done["completed"], [first["stop_id"], second["stop_id"]])
                self.assertEqual(done["history"][1]["order"], 2)
                replay = c.post(endpoint + "/event", json={"revision": 1, "kind": "complete",
                    "vehicle": "Vehicle 1", "stop_id": second["stop_id"]})
                self.assertEqual(replay.status_code, 409)
                c.delete(endpoint)
                self.assertEqual(c.post("/api/v2/dynamic/resume", json={"checkpoint": done["checkpoint"]}).status_code, 409)

# Only run the new test, not inherited regression tests a second time.
for name in dir(DynamicTests):
    if name.startswith("test_"):
        setattr(OfflineRecoveryTests, name, None)
del DynamicTests
