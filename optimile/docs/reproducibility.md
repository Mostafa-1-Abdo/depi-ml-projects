# Reproducibility and deployment

This guide documents the V1 workflow without including the large datasets or trained models in Git. The figures in the README are historical experiment results; reproducing them requires the original compatible artifacts, split definitions and notebooks.

## Quickstart

Python 3.12 is recommended. Use the pinned serving libraries and compatible model artifacts.

### 1. Clone and install

```bash
git clone https://github.com/Mostafa-1-Abdo/depi-ml-projects.git
cd depi-ml-projects
python -m venv .venv
```

Activate the environment with the command for your shell:

- Windows Git Bash: `source .venv/Scripts/activate`
- Windows PowerShell: `.\.venv\Scripts\Activate.ps1`
- macOS/Linux: `source .venv/bin/activate`

```bash
python -m pip install -r requirements.txt
cd optimile
```

### 2. Configure model artifacts

The repository intentionally excludes trained models, history tables and full datasets. Prepare the eight serving files or configure trusted remote artifacts as described in [Serving artifacts](#serving-artifacts).

### 3. Launch the dashboard

```bash
python -m streamlit run src/serving/dashboard.py
```

Open http://localhost:8501 and import a compatible CSV manifest or enter stops manually.

Required CSV columns: `stop_id`, `lat`, `lng`, `packages`, `volume_cm3`, `max_pkg_volume_cm3`. Optional: `station_code`, `departure_time`, `zone_id`, `has_time_window`, `tw_start_h`, `tw_end_h`.

### 4. Run the API (optional)

```bash
python -m uvicorn src.serving.app:app --host 127.0.0.1 --port 8000
```

- Health: http://127.0.0.1:8000/health
- Swagger UI: http://127.0.0.1:8000/docs
- Endpoint reference and example: [API reference](api.md)

For CPU-only container serving, see [API container](#api-container).

## Serving artifacts

Place the following eight files under the repository root (or the directory specified by `OPTIMILE_DRIVE_ROOT`).

```text
workspace/artifacts/
├── tier1/
│   ├── tier1_best_tree_model.joblib
│   └── place_history_tables.npz
├── tier2/
│   ├── tier2_best_tree_model.joblib
│   ├── tier2_feature_cols.json
│   ├── tier2_cat_mappings.json
│   └── tier2_place_history.pkl
└── tier3/
    ├── tier3_ppo_policy.pt
    └── tier3_config.json
```

The repository cannot reconstruct these files from metrics alone. Retrieve them from the original authorized artifact store or train compatible models using the notebooks. Load only trusted artifacts: joblib, pickle and PyTorch checkpoint deserialization can execute code.

The API and the Streamlit dashboard can also download missing files from a **trusted Hugging Face model repository** configured with `HF_ARTIFACTS_REPO`. This value is a model repository ID (owner/name), not a Git URL; the eight files must be stored there at its root with their exact filenames. Set `HF_TOKEN` only if authenticated read access is needed. Never commit tokens, secrets or downloaded binaries.

For an external workspace, set `OPTIMILE_DRIVE_ROOT` to the directory containing both `data/` and `workspace/`. The default is the checkout root unless a configured candidate contains the workspace. The variable can be set directly in the shell; the Python code does not automatically load a .env file. In Git Bash, for example:

```bash
export OPTIMILE_DRIVE_ROOT="/d/Cache/OptiMile_Drive"
```

Streamlit Cloud can read `HF_ARTIFACTS_REPO`, `HF_TOKEN` and `WARMUP_ON_STARTUP` from its Secrets UI. Default Streamlit warmup is off; FastAPI attempts startup warmup if artifacts are available.

### Optional artifacts

For route-by-ID prediction, copy `raw_routes_cache_full.pkl` into `workspace/artifacts/tier3/`. For report generation, copy the following experiment CSVs as available:

- Tier 1: `tier1_val_benchmark.csv`
- Tier 2: `results_summary.csv`
- Tier 3: `tier3_val_benchmark.csv`, `tier3_route_results.csv`, `tier3_e2e_tier1_check.csv`

Other training artifacts listed in `src/pipeline/config.yaml` (such as the BC policy and native CatBoost model) are required for complete workspace verification, but not basic manifest inference.

## Data preparation

The source is the Amazon Last Mile Routing Research Challenge 2021. The historical source archive was made available at `s3://amazon-last-mile-challenges/almrrc2021/`. Obtain the dataset according to its terms and inspect its structure before copying the model-build inputs. The original challenge evaluation files are distinct from the model-build train/validation/test splits.

The preparation script expects:

```text
data/raw/model_build_inputs/
├── route_data.json
├── package_data.json
├── travel_times.json
└── actual_sequences.json
```

Retain any additional challenge files separately; the preparation script above does not require `invalid_sequence_scores.json`.

Install offline dependencies in a dedicated environment:

```bash
python -m pip install -r requirements-serving.txt pyarrow ijson tqdm
python -m src.pipeline.run_pipeline --prepare --skip-tracker --skip-eval
```

This uses the route-level 70/15/15 split with seed 42 and creates six Parquet files under `data/processed/dataset_01/` (Tier 1 and Tier 2, each with train, val and test). It then verifies the datasets. It **does not train the models** automatically. The default path or an explicit `OPTIMILE_DRIVE_ROOT` can be used.

## Training experiments

Run the experiments in their respective notebooks, using compatible pinned libraries and the original configuration:

1. `notebooks/tier1/linear_models.ipynb` and `notebooks/tier1/tree_based_models.ipynb` compare regression models for pairwise travel duration.
2. `notebooks/tier2/tree_based_models.ipynb` estimates planned service duration.
3. `notebooks/tier3/PPO.ipynb` trains and evaluates a Pointer Actor-Critic with behavior cloning and masked PPO, followed by Best-of-K and local search.

The notebooks were authored in Colab and retain their original Google Drive locations and recorded outputs. If using a new workspace, adjust the notebook's root variable to the mounted directory containing the inputs and artifacts. Choose the appropriate compatible PyTorch GPU distribution for training; the Docker serving build intentionally uses CPU PyTorch. The current configuration and documentation do not alter historical training splits, model weights or notebooks.

## Offline reports and MLflow

With experiment CSVs in the paths above:

```bash
python -m src.pipeline.run_pipeline --skip-verify --skip-tracker
# Or aggregate just the report:
python -m src.pipeline.evaluate_e2e
# Include tracking when the matching MLflow dependencies/workspace are available:
python -m src.pipeline.evaluate_e2e --log-mlflow
```

The report is saved to `workspace/reports/e2e_evaluation_report.json` and `e2e_evaluation_report.md`. The standalone primary benchmark is read from the PPO model row in the available tier3 benchmark CSV; validation rows are preferred if the CSV identifies a split. The 10-route cascading check is read independently from its CSV. Missing artifacts are reported as partial results rather than substituted with headline constants. The original reporting implementation records the cascading gap in the historical `gain_pct` field.

## API container

From the checkout, create a CPU-only serving image:

```bash
docker build -t optimile:local .
```

For local files on macOS/Linux, mount the artifact directory:

```bash
docker run --rm -p 8000:8000 -v "$(pwd)/workspace/artifacts:/app/workspace/artifacts:ro" optimile:local
```

For Windows PowerShell, use a resolved host path with `--mount`:

```powershell
$artifacts = (Resolve-Path .\workspace\artifacts).Path
docker run --rm -p 8000:8000 --mount "type=bind,source=$artifacts,target=/app/workspace/artifacts,readonly" optimile:local
```

If downloading from Hugging Face instead of mounting, supply a local `.env` file (never track it) with `HF_ARTIFACTS_REPO` and, where needed, `HF_TOKEN`. Avoid mounting a read-only destination when the container must download missing artifacts:

```bash
docker run --rm -p 8000:8000 --env-file .env optimile:local
```

Open `http://localhost:8000/docs`; `/health` checks file availability and can report not-ready without models. Use a properly sized host and secure the API before public exposure. The public demo currently uses direct Streamlit inference; the separate API deployment remains an optional operational path.

## Verification

The original [Docker build workflow](../../.github/workflows/docker.yml) verifies the container build. It does not constitute a model-accuracy benchmark. A local syntax check can be run from the OptiMile directory:

```bash
python -m compileall -q src scripts
```

Historical functional smoke test (DLA3, four stops; model estimates, not measured delivery savings):

| Metric | Result |
| :--- | :--- |
| **Optimized Sequence** | `DEPOT_DLA3 → S2 → S4 → S1 → S3` |
| **Drive Time (Tier 1 LightGBM + Tier 3)** | `27.6 min` (`1,655.15 s`) |
| **Service Time (Tier 2 CatBoost)** | `7.5 min` (`448.50 s`) |
| **Total Route Duration** | `35.1 min` (`2,103.65 s`) |
| **Saving vs. Input Order** | **+23.13%** (vs. `2,153.05 s`) |
| **Saving vs. Nearest Neighbor** | **+2.59%** (vs. `1,699.10 s`) |
