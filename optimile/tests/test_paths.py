import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.pipeline import paths


class PathsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.repo = self.root / "checkout"
        self.repo.mkdir()
        self.external = self.root / "external"
        self.external.mkdir()
        self.cfg = {
            "drive": {"workspace_rel": "workspace", "local_candidates": [str(self.external)]},
            "paths": {"reports_rel": "workspace/reports"},
            "artifacts": {"tier1": ["model.joblib"]},
        }
        self.env = patch.dict(os.environ, {paths.ENV_DRIVE_ROOT: ""})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.repo_patch = patch.object(paths, "repo_root", return_value=self.repo)
        self.repo_patch.start()
        self.addCleanup(self.repo_patch.stop)
        self.colab = patch.object(paths, "_is_colab", return_value=False)
        self.colab.start()
        self.addCleanup(self.colab.stop)

    def test_environment_override_and_config_object(self):
        with patch.dict(os.environ, {paths.ENV_DRIVE_ROOT: str(self.external)}):
            resolved = paths.build_paths(config=self.cfg, create_missing_dirs=True)
        self.assertEqual(resolved.repo_root, self.repo)
        self.assertEqual(resolved.drive_root, self.external)
        self.assertEqual(resolved.processed_dataset_dir, self.external / "data/processed/dataset_01")
        self.assertTrue(resolved.reports_dir.is_dir())
        self.assertEqual(paths.check_required_artifacts(resolved, self.cfg), {"tier1": ["model.joblib"]})

    def test_empty_checkout_does_not_shadow_configured_candidate(self):
        # A Git checkout creates workspace/.gitkeep, and a previous path check
        # may create empty tier directories. Neither contains model/data files.
        (self.repo / "workspace/artifacts/tier1").mkdir(parents=True)
        (self.repo / "workspace/.gitkeep").touch()
        self.assertEqual(paths.resolve_drive_root(self.cfg), self.external)

    def test_local_artifact_takes_precedence_over_candidate(self):
        artifact_dir = self.repo / "workspace/artifacts/tier1"
        artifact_dir.mkdir(parents=True)
        (artifact_dir / "model.joblib").touch()
        self.assertEqual(paths.resolve_drive_root(self.cfg), self.repo)

    def test_fallback_and_config_path_exclusivity(self):
        cfg = {"drive": {"workspace_rel": "runtime"}}
        resolved = paths.build_paths(config=cfg, create_missing_dirs=True)
        self.assertEqual(resolved.drive_root, self.repo)
        self.assertEqual(resolved.artifacts_tier1_dir, self.repo / "runtime/artifacts/tier1")
        with self.assertRaisesRegex(ValueError, "either config_path or config"):
            paths.build_paths(self.repo / "config.yaml", config=cfg)


if __name__ == "__main__":
    unittest.main()
