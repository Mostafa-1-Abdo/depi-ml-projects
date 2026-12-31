"""Public demo deployment asset and API safety contract."""
from hashlib import sha256
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from scripts.install_demo_bundle import install, REQUIRED, DATA


class DemoBundleTests(unittest.TestCase):
    def test_only_runtime_files_installed_and_bad_hash_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "bundle.zip"
            case = {"manifest": "manifests/example.json", "matrix": "road_baselines/example.json",
                    "reference_matrix": "matrices/example.json"}
            with ZipFile(archive, "w") as z:
                for name in REQUIRED:
                    z.writestr(name, json.dumps([case]) if name == DATA + "road_reference_cases.json" else "fixture")
                for path in case.values():
                    z.writestr(DATA + path, "{}")
                z.writestr("workspace_v2/mlflow.db", "not for hosting")
                z.writestr("data_v2/processed/private.parquet", "not for hosting")
            checksum = sha256(archive.read_bytes()).hexdigest()
            install(str(archive), checksum, root / "demo")
            self.assertTrue((root / "demo" / DATA / case["manifest"]).is_file())
            self.assertFalse((root / "demo/workspace_v2/mlflow.db").exists())
            self.assertFalse((root / "demo/data_v2/processed").exists())
            with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                install(str(archive), "0" * 64, root / "rejected")
            self.assertFalse((root / "rejected").exists())

    def test_hosted_demo_disables_real_traffic_and_raw_prediction(self):
        from fastapi.testclient import TestClient
        from src.serving.v2_api import app, LIVE_TRAFFIC_CACHE
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
            "os.environ", {"OPTIMILE_PUBLIC_DEMO": "1", "OPTIMILE_TOMTOM_KEY": "fake",
                           "OPTIMILE_V2_DATA": tmp, "OPTIMILE_V2_ARTIFACTS": tmp}
        ):
            self.assertFalse(LIVE_TRAFFIC_CACHE.available())
            client = TestClient(app)
            self.assertEqual(client.get("/ready").status_code, 503)
            self.assertEqual(client.post("/predict", json={}).status_code, 403)
            self.assertEqual(client.post("/api/v2/plan", content=b"x" * (513 * 1024)).status_code, 413)
