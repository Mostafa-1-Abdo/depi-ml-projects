<div align="center">

<img src="assets/logo.gif" alt="OptiMile Animated Logo" width="380" />

# OptiMile
### Route Intelligence & Last-Mile Optimization System

**A parallel two-branch Machine Learning & Reinforcement Learning pipeline that predicts leg travel times, estimates per-stop service dwell durations in parallel, and solves open last-mile delivery routes with live ETA/ETD scheduling.**

[![Live Demo](https://img.shields.io/badge/Live%20Demo-Streamlit%20Cloud-FF4B4B?style=flat-square&logo=streamlit&logoColor=white)](https://optimile.streamlit.app)
[![Docker CI](https://github.com/Mostafa-1-Abdo/depi-ml-projects/actions/workflows/docker.yml/badge.svg)](https://github.com/Mostafa-1-Abdo/depi-ml-projects/actions/workflows/docker.yml)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)](#quickstart)
[![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)](#api-reference)
[![Streamlit](https://img.shields.io/badge/UI-Streamlit-FF4B4B?style=flat-square&logo=streamlit&logoColor=white)](#route-intelligence-dashboard)
[![LightGBM](https://img.shields.io/badge/Tier%201-LightGBM-02569B?style=flat-square)](#architecture)
[![CatBoost](https://img.shields.io/badge/Tier%202-CatBoost-FFCC00?style=flat-square&logoColor=black)](#architecture)
[![PPO](https://img.shields.io/badge/Tier%203-PPO%20%2B%202--opt%2FOr--opt-2FD6A1?style=flat-square)](#architecture)

</div>

---

## Why OptiMile?

Last-mile delivery routing breaks down when static distance matrices ignore real-world travel dynamics and stop-level service times. **OptiMile** solves this as a **parallel two-branch inference system**:

1. **Branch 1 (Sequencing):** Predicts pairwise travel durations between the depot and every delivery stop using **LightGBM** (`Tier 1`), then optimizes the open-route visit sequence using a **PPO policy** refined with **2-opt / Or-opt** local search (`Tier 3`).
2. **Branch 2 (ETA / Dwell):** Estimates stop-level dwell/service durations in parallel using **CatBoost** (`Tier 2`) on package and zone features, ensuring **Zero Service-Time Leakage** inside the optimizer.
3. **Merging:** Combines both branches at **Serving / Streamlit** to output ordered stops, total shift duration, and per-stop ETA/ETD schedules.

The system is built with both a **FastAPI** REST backend and a dark-mode **Streamlit Route Intelligence** dashboard.

---

## Live Demo & Deployment Note

- **Live Demo:** [`optimile.streamlit.app`](https://optimile.streamlit.app)
- **How the live demo is deployed:** The **FastAPI backend** (`src/serving/app.py`) is a core part of the project architecture. However, since we didn't find a suitable hosting setup for the heavy multi-model backend, we configured the **Streamlit** app (`src/serving/dashboard.py`) to call the inference pipeline directly in-process via `src/serving/predictor.py`, and deployed that live on Streamlit Cloud.
- **FastAPI Backend:** The API server and `Dockerfile` remain fully implemented in the repository for running the full separated backend/frontend setup locally or on a dedicated server.

---

## Architecture

```text
  JSON Payload / CSV Manifest / Inline Edits
                      │
          ┌───────────┴───────────┐
          ▼                       ▼
  ┌───────────────┐       ┌──────────────────────────┐
  │ FastAPI       │       │ Streamlit Dashboard      │
  │ src/serving/  │       │ src/serving/dashboard.py │
  │ app.py        │       │ • Dark-mode UI + Logo    │
  │               │       │ • pydeck Map & Fullscreen│
  └───────┬───────┘       └────────────┬─────────────┘
          └───────────┬────────────────┘
                      ▼
        ┌───────────────────────────┐
        │ src/serving/predictor.py  │
        │ Artifact checks & warmup  │
        └─────────────┬─────────────┘
                      ▼
        ┌───────────────────────────┐
        │ src/inference/            │
        │ Parallel 2-Branch Pipeline│
        └───────┬───────────┬───────┘
                │           │
     ┌──────────▼───────────▼──┐    ┌───────────────────────────┐
     │ Branch 1: Sequencing    │    │ Branch 2: Parallel ETA    │
     │ Tier 1 (LightGBM)       │    │ Tier 2 (CatBoostReg.)     │
     │    ▼                    │    │ Per-stop service dwell    │
     │ Tier 3 (PPO + 2/Or-opt) │    │ (NOT fed into Tier 3)     │
     └──────────┬──────────────┘    └─────────────┬─────────────┘
                └──────────────┬──────────────────┘
                               ▼
              Merged at Serving / Streamlit (ETA/ETD)
```

| Tier | Module | Core Method / Artifact | Output |
| :--- | :--- | :--- | :--- |
| **Tier 1** | `tier1_inference` | `LightGBM` (travel-time matrix predictor) | Pairwise leg drive durations (s) |
| **Tier 2** | `tier2_inference` | `CatBoostRegressor` (`tier2_best_tree_model.joblib`) | Per-stop service/dwell time (s) — parallel |
| **Tier 3** | `tier3_inference` | `PPO_BestOfK_2opt_Oropt` | Open-route stop order & route score |

> **Planning Note & Data Governance:** Time-window fields (`has_time_window`, `tw_start_h`, `tw_end_h`) are used as **model features** rather than hard feasibility constraints. Because ~92% of packages lack hard time windows, **Tier 2** runs in parallel for ETA/shift duration and is **not** fed into **Tier 3** routing decisions (**Zero Service-Time Leakage**).

---

## Verified Benchmarks & Data Governance

- **Dataset & Split:** Expanded from the Amazon Last Mile Routing Research Challenge 2021 (`9,184` routes across 5 US cities); route-level `70/15/15` split (`seed 42`) with `407` hold-out test routes.
- **Zero Service-Time Leakage:** Tier 2 runs in parallel for ETA/shift duration and is **not** fed into Tier 3 routing decisions. Full `VRPTW` enforcement and routing-aware E2E loss remain future work.

| Evaluation Scope | Metric | Result |
| :--- | :--- | :--- |
| **Tier 1 (`LightGBM`)** | Transit-time matrix | `MAE 45.21 s` · `R² 0.946` |
| **Tier 2 (`CatBoost`)** | Service-time model (parallel) | `MAE 49.17 s` |
| **Tier 3 Standalone (True matrices, 407 routes)** | Gain vs. human drivers | **+11.63%** |
| **E2E Check (`Tier 1 → Tier 3`, 10 routes)** | Cascading gap (future work) | **+22.18%** |

---

## Verified Smoke-Test Benchmark (`DLA3`, 4 stops)

| Metric | Result |
| :--- | :--- |
| **Optimized Sequence** | `DEPOT_DLA3 → S2 → S4 → S1 → S3` |
| **Drive Time (Tier 1 LightGBM + Tier 3)** | `27.6 min` (`1,655.15 s`) |
| **Service Time (Tier 2 CatBoost)** | `7.5 min` (`448.50 s`) |
| **Total Route Duration** | `35.1 min` (`2,103.65 s`) |
| **Saving vs. Input Order** | **+23.13%** (vs. `2,153.05 s`) |
| **Saving vs. Nearest Neighbor** | **+2.59%** (vs. `1,699.10 s`) |

---

## Route Intelligence Dashboard

The Streamlit UI (`src/serving/dashboard.py`) runs directly on top of `src/serving/predictor.py`—no FastAPI or Docker container required for local exploration or Streamlit Cloud hosting.

- **Interactive `pydeck` Map:** Switch between `Entire route`, `Delivery stops only` (ideal when a depot sits far from a dense delivery cluster), or single-stop focus.
- **Fullscreen Mode:** Expands the map to fill the viewport while keeping the manifest mounted off-screen so inline edits survive exiting fullscreen.
- **Exact Web Mercator Framing:** `Fit route` recalculates camera center and zoom using 512px Web Mercator math tailored to standard or fullscreen viewports.
- **Smart Input Guard:** Tracks a SHA-256 signature of the manifest and depot to clear stale routes automatically, while keeping `HH:MM` departure clock updates live.
- **Safe Manifest I/O:** Import CSVs (auto-detects `station_code` and `departure_time` if present), edit inline, and export formula-sanitized schedule and route CSVs.

---

## Project Structure

```text
optimile/
├── assets/
│   └── logo.gif                     # Animated brand mark rendered in dashboard empty state
├── data/
│   ├── processed/                   # Processed datasets (ignored via .gitignore; .gitkeep tracked)
│   └── raw/                         # Raw datasets (ignored via .gitignore; .gitkeep tracked)
├── notebooks/
│   ├── tier1/
│   │   ├── linear_models.ipynb
│   │   └── tree_based_models.ipynb
│   ├── tier2/
│   │   └── tree_based_models.ipynb
│   └── tier3/
│       └── PPO.ipynb
├── scripts/
│   └── export_eval_route_csv.py
├── src/
│   ├── __init__.py
│   ├── prepare_data.py
│   ├── verify_data.py
│   ├── inference/
│   │   ├── __init__.py
│   │   ├── feature_engineering.py
│   │   ├── tier1_inference.py
│   │   ├── tier2_inference.py
│   │   ├── tier3_inference.py
│   │   └── tier_integration.py
│   ├── pipeline/
│   │   ├── __init__.py
│   │   ├── config.yaml
│   │   ├── evaluate_e2e.py
│   │   ├── paths.py
│   │   ├── run_pipeline.py
│   │   └── tracker.py
│   └── serving/
│       ├── __init__.py
│       ├── app.py                   # FastAPI REST API server
│       ├── dashboard.py             # Streamlit Route Intelligence UI
│       └── predictor.py             # Model warmup, artifact checks, live route prediction
├── workspace/                       # Runtime artifacts, MLflow DB & reports (ignored via .gitignore; .gitkeep tracked)
├── .dockerignore
├── .gitignore
├── Dockerfile                       # Container build for server deployment
├── README.md
├── requirements-serving.txt         # Serving runtime dependencies
└── requirements.txt                 # Full project dependencies
```

---

## Quickstart

### 1. Install Dependencies
```bash
git clone <your-repo-url>
cd DEPI-ML-Projects/optimile
pip install -r requirements-serving.txt
```

### 2. Launch the Streamlit Dashboard
```bash
python -m streamlit run src/serving/dashboard.py
```
Open `http://localhost:8501`.

**CSV Manifest Columns:**
- **Required:** `stop_id`, `lat`, `lng`, `packages`, `volume_cm3`, `max_pkg_volume_cm3`
- **Optional:** `station_code`, `departure_time`, `zone_id`, `has_time_window`, `tw_start_h`, `tw_end_h`

### 3. Launch the FastAPI Server
```bash
python -m uvicorn src.serving.app:app --host 127.0.0.1 --port 8000
```
- **Health check:** `http://127.0.0.1:8000/health`
- **Swagger UI:** `http://127.0.0.1:8000/docs`

---

## API Reference

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/health` | Verifies Tier 1–3 artifacts and warmup status |
| `GET` | `/stations` | Lists available depot stations |
| `GET` | `/routes` | Lists cached/available routes |
| `POST` | `/predict/route` | Runs live Tier 1–3 optimization on custom stops JSON |
| `POST` | `/predict/by-id` | Runs prediction on a route by ID |
| `GET` | `/metrics/e2e` | Returns offline E2E evaluation metrics |

<details>
<summary><b>Sample Request — <code>POST /predict/route</code></b></summary>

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
</details>