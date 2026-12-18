# OptiMile — Last-Mile Route Optimization System

An end-to-end machine learning and reinforcement learning pipeline for last-mile delivery route optimization. Given a depot station and a list of delivery stops, **OptiMile** predicts leg travel times, estimates per-stop service durations, and outputs an optimized visit sequence with full ETA/ETD schedules.

## Architecture

OptiMile runs a three-tier inference pipeline orchestrated through `src/inference/` and served via both a **FastAPI** backend and an interactive **Streamlit** dashboard:

1. **Tier 1 — Travel-Time Matrix (`tier1_inference`)**  
   Predicts pairwise travel times between the depot and all delivery stops.
2. **Tier 2 — Service Dwell Estimation (`tier2_inference`)**  
   Predicts stop-level service/dwell duration using a serialized `CatBoostRegressor` (`tier2_best_tree_model.joblib`).
3. **Tier 3 — Route Sequence Optimization (`tier3_inference`)**  
   Optimizes stop order using a PPO policy with local search polishing (`PPO_BestOfK_2opt_Oropt`).

## Project Structure

```text
optimile/
├── notebooks/                  # Training & experimentation notebooks (Tiers 1–3)
├── src/
│   ├── pipeline/               # Path resolution, config.yaml, E2E evaluation scripts
│   ├── inference/              # Unified Tier 1–3 live inference workflow
│   └── serving/
│       ├── predictor.py        # Model warmup, artifact checks, live route prediction
│       ├── app.py              # FastAPI REST API server
│       └── dashboard.py        # Streamlit interactive route optimization UI
├── Dockerfile                  # Optional container build for cloud deployment
├── .dockerignore
├── requirements-serving.txt    # Serving runtime dependencies
└── README.md
```

> **Note:** Local datasets (`data/`), MLflow logs (`mlruns/`), and trained model artifacts (`workspace/`) are excluded via `.gitignore`.

## Quickstart (Local)

### 1. Run the FastAPI Server
From the repository root:

```bash
python -m uvicorn src.serving.app:app --host 127.0.0.1 --port 8000
```

- Health check: `[http://127.0.0.1:8000/health](http://127.0.0.1:8000/health)`
- Interactive Swagger UI: `[http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)`

### 2. Run the Streamlit Dashboard
Runs directly on top of `src/serving/predictor.py` (no FastAPI or Docker required):

```bash
python -m streamlit run src/serving/dashboard.py
```

Open `http://localhost:8501` to edit stops interactively or upload a CSV with columns:
`stop_id, lat, lng, packages, volume_cm3, max_pkg_volume_cm3` (optional: `zone_id, has_time_window, tw_start_h, tw_end_h`).

## API Endpoints

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/health` | Verifies all Tier 1–3 artifacts and warmup status |
| `GET` | `/stations` | Lists available depot stations |
| `GET` | `/routes` | Lists cached/available routes |
| `POST` | `/predict/route` | Runs live Tier 1–3 optimization on custom stops JSON |
| `POST` | `/predict/by-id` | Runs prediction on a route by ID |
| `GET` | `/metrics/e2e` | Returns offline E2E evaluation metrics |

### Sample Request (`POST /predict/route`)

```json
{
  "station": "DLA3",
  "stops": [
    {"stop_id": "S1", "lat": 34.015, "lng": -118.130, "packages": 2, "volume_cm3": 8000, "max_pkg_volume_cm3": 5000, "zone_id": "A-1.2B"},
    {"stop_id": "S2", "lat": 34.022, "lng": -118.155, "packages": 1, "volume_cm3": 3000, "max_pkg_volume_cm3": 3000, "zone_id": "A-1.2C"},
    {"stop_id": "S3", "lat": 34.009, "lng": -118.120, "packages": 4, "volume_cm3": 15000, "max_pkg_volume_cm3": 6000, "zone_id": "B-2.1A"},
    {"stop_id": "S4", "lat": 34.030, "lng": -118.140, "packages": 1, "volume_cm3": 2500, "max_pkg_volume_cm3": 2500, "zone_id": "B-2.1A"}
  ],
  "seed": 42
}
```

### Verified Smoke-Test Output (`DLA3`, 4 stops)

| Metric | Value |
| :--- | :--- |
| Optimized Order | `DEPOT_DLA3 → S2 → S4 → S1 → S3` |
| Drive Time (Tier 1 + 3) | `27.6 min` (`1655.15 s`) |
| Service Time (Tier 2 CatBoost) | `7.5 min` (`448.50 s`) |
| Total Route Time | `35.1 min` (`2103.65 s`) |
| Saving vs. Input Order | **+23.13%** (vs. `2153.05 s`) |
| Saving vs. Nearest Neighbor | **+2.59%** (vs. `1699.10 s`) |