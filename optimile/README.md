<div align="center">

<img src="assets/logo.gif" alt="OptiMile Animated Logo" width="380" />

# OptiMile
### Route Intelligence & Last-Mile Optimization System

**An end-to-end Machine Learning & Reinforcement Learning pipeline that predicts leg travel times, estimates per-stop service dwell durations, and solves open last-mile delivery routes with live ETA/ETD scheduling.**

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

Last-mile delivery routing breaks down when static distance matrices ignore real-world travel dynamics and stop-level service times. **OptiMile** solves this as a **three-tier inference system**:

1. **Predicts** pairwise travel durations between the depot and every delivery stop using **LightGBM**.
2. **Estimates** stop-level dwell/service durations using **CatBoost** on package and zone features.
3. **Optimizes** the open-route visit sequence (starting at the depot, ending at the final stop) using a **PPO policy** refined with **2-opt / Or-opt** local search.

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
        │ Unified 3-Tier Pipeline   │
        └───────┬───────────┬───────┘
                │           │
     ┌──────────▼─┐   ┌─────▼──────────┐   ┌───────────────────────────┐
     │ Tier 1     │   │ Tier 2         │   │ Tier 3                    │
     │ Travel-Time│   │ Service Dwell  │   │ Sequence Optimization     │
     │ LightGBM   │   │ CatBoostReg.   │   │ PPO_BestOfK_2opt_Oropt    │
     └────────────┘   └────────────────┘   └───────────────────────────┘
```

| Tier | Module | Core Method / Artifact | Output |
| :--- | :--- | :--- | :--- |
| **Tier 1** | `tier1_inference` | `LightGBM` (travel-time matrix predictor) | Pairwise leg drive durations (s) |
| **Tier 2** | `tier2_inference` | `CatBoostRegressor` (`tier2_best_tree_model.joblib`) | Per-stop service/dwell time (s) |
| **Tier 3** | `tier3_inference` | `PPO_BestOfK_2opt_Oropt` | Open-route stop order & ETA/ETD schedule |

> **Planning Note:** Time-window fields (`has_time_window`, `tw_start_h`, `tw_end_h`) are used as **model features** rather than hard feasibility constraints.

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
│   └── logo.gif                # Animated brand mark rendered in dashboard empty state
├── notebooks/                  # Training & experimentation notebooks (Tiers 1–3)
├── src/
│   ├── pipeline/               # Path resolution, config.yaml, E2E evaluation scripts
│   ├── inference/              # Unified Tier 1–3 live inference workflow
│   └── serving/
│       ├── predictor.py        # Model warmup, artifact checks, live route prediction
│       ├── app.py              # FastAPI REST API server
│       └── dashboard.py        # Streamlit Route Intelligence UI
├── Dockerfile                  # Container build for server deployment
├── .dockerignore
├── requirements-serving.txt    # Serving runtime dependencies
└── README.md
```

> **Note:** Local datasets (`data/`), MLflow logs (`mlruns/`), and trained model artifacts (`workspace/`) are excluded via `.gitignore`.

---

## Quickstart

### 1. Install Dependencies
```bash
git clone <your-repo-url>
cd DEPI-ML-Projects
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