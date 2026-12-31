"""Optional V2 PPO checkpoint compatibility after retiring V1-specific code."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
import numpy as np


@unittest.skipUnless(importlib.util.find_spec("torch") is not None, "Optional RL dependency")
class PPOPolicyTests(unittest.TestCase):
    def test_v2_checkpoint_load_and_open_route(self):
        import torch
        from src.routing.ppo import PointerActorCritic, predict_route_order
        from src.simulation.train_tier3_ppo import run
        self.assertTrue(callable(run))
        torch.set_num_threads(2)
        torch.manual_seed(42)
        route = {"n": 3, "lat": [30.04, 30.05, 30.06], "lng": [31.24, 31.25, 31.26],
                 "packages": [0, 1, 2], "volume": [0, 1000, 2000], "maxvol": [0, 1000, 1000],
                 "zone_raw": ["", "A-1.1A", "A-2.1B"], "has_tw": [0, 0, 0],
                 "tw_start_h": [0, 0, 0], "tw_end_h": [0, 0, 0],
                 "M": np.array([[0, 20, 40], [15, 0, 10], [30, 20, 0]], dtype=np.float32)}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            model = PointerActorCritic(fdim=12, pdim=12, d=64, nlayers=2, heads=4, dropout=0.)
            torch.save({"state": model.state_dict(), "source_kind": "simulation"}, root / "tier3_ppo_policy.pt")
            config = {"fdim": 12, "pdim": 12, "d_model": 64, "n_layers": 2, "heads": 4,
                      "dropout": 0., "tau": 20., "top_k_neighbors": 2, "final_k": 2,
                      "top_m_polish": 2, "local_search_max_passes": 2, "use_oropt": True,
                      "ppo_policy_file": "tier3_ppo_policy.pt", "best_strategy": "fixture"}
            (root / "tier3_config.json").write_text(json.dumps(config))
            outcome = predict_route_order(route, artifacts_dir=root, seed=42)
            self.assertEqual(outcome["sequence"][0], 0)
            self.assertEqual(sorted(outcome["sequence"]), [0, 1, 2])
            self.assertGreater(outcome["drive_time_seconds"], 0)
