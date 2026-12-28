import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.pipeline.evaluate_e2e import build_e2e_report, save_reports
from src.pipeline.paths import ENV_DRIVE_ROOT, build_paths, load_config
from src.pipeline.run_pipeline import main


class ReportingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        env = patch.dict(os.environ, {ENV_DRIVE_ROOT: str(self.root)})
        env.start()
        self.addCleanup(env.stop)
        self.cfg = load_config()
        self.paths = build_paths(config=self.cfg, create_missing_dirs=True)

    def test_missing_artifacts_do_not_invent_benchmark_values(self):
        # Exercise the implicit build_paths(config=...) path as well.
        report = build_e2e_report(config=self.cfg)
        self.assertEqual(report["evaluation_status"], "partial")
        self.assertIsNone(report["headline_benchmarks"]["primary_gain_pct"])
        check = report["headline_benchmarks"]["e2e_sanity_check"]
        self.assertIsNone(check["gap_pct"])
        self.assertEqual(check["routes_count"], 0)

    def test_separate_benchmarks_and_legacy_report_alias(self):
        (self.paths.artifacts_tier3_dir / "tier3_val_benchmark.csv").write_text(
            "Model,vs_Driver_%,split\nPPO_BestOfK_2opt_Oropt,12,val\nPPO_BestOfK_2opt_Oropt,10,test\n",
            encoding="utf-8",
        )
        (self.paths.artifacts_tier3_dir / "tier3_e2e_tier1_check.csv").write_text(
            "Cascading_Gap_%\n10\n30\n", encoding="utf-8"
        )
        report = build_e2e_report(paths=self.paths, config=self.cfg)
        headlines = report["headline_benchmarks"]
        self.assertEqual(headlines["primary_gain_pct"], 12.0)
        self.assertEqual(headlines["e2e_sanity_check"]["gap_pct"], 20.0)
        self.assertEqual(headlines["e2e_sanity_check"]["gain_pct"], 20.0)
        self.assertEqual(headlines["e2e_sanity_check"]["routes_count"], 2)
        outputs = save_reports(report, self.paths)
        self.assertIn("Mean cascading gap:** 20.00%", outputs["markdown"].read_text(encoding="utf-8"))
        self.assertEqual(json.loads(outputs["json"].read_text(encoding="utf-8"))["headline_benchmarks"], headlines)

    def test_pipeline_report_works_without_training_or_tracking(self):
        self.assertEqual(main(["--skip-verify", "--skip-tracker"]), 0)
        self.assertTrue((self.paths.reports_dir / "e2e_evaluation_report.json").is_file())

    def test_validation_requires_all_six_parquets(self):
        self.paths.processed_dataset_dir.mkdir(parents=True, exist_ok=True)
        for tier in (1, 2):
            (self.paths.processed_dataset_dir / f"tier{tier}_train.parquet").touch()
        # Only train files are present; should report incomplete data instead
        # of attempting to load the missing validation/test files.
        self.assertEqual(main(["--skip-tracker", "--skip-eval"]), 1)


if __name__ == "__main__":
    unittest.main()
