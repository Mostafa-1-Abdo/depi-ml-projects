<div align="center">
  <img src="assets/logo.gif" alt="OptiMile" width="380" />

  # OptiMile

  **Hybrid ML to RL Last Mile Routing System**

  Predict travel and service durations, optimize the delivery sequence, and turn a manifest into an actionable route plan.

  [![Live demo](https://img.shields.io/badge/Live%20Demo-Streamlit-FF4B4B?style=flat-square&logo=streamlit&logoColor=white)](https://optimile.streamlit.app)
  [![CI](https://github.com/Mostafa-1-Abdo/depi-ml-projects/actions/workflows/docker.yml/badge.svg)](https://github.com/Mostafa-1-Abdo/depi-ml-projects/actions/workflows/docker.yml)
  [![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white)](docs/reproducibility.md#quickstart)
  [![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)](docs/api.md)
  [![License MIT](https://img.shields.io/badge/License-MIT-blue?style=flat-square)](../LICENSE)

  [Live demo](https://optimile.streamlit.app) · [Documentation](#documentation) · [Benchmarks](#verified-benchmarks) · [Roadmap](#roadmap)
</div>

## Overview

OptiMile is a route-intelligence research system for single-vehicle last-mile delivery. Distance alone is not a reliable measure of travel duration, and choosing a good sequence becomes difficult as the number of stops grows. OptiMile combines supervised learning, reinforcement learning and asymmetric local search to produce an ordered delivery itinerary.

| Input | Output |
| --- | --- |
| Depot, delivery-stop coordinates, package features, optional zones and time windows | Optimized open-route stop order, estimated driving and planned service durations, per-stop ETA/ETD, baseline comparisons and an interactive map |

The original research objective is to optimize the sequence using supplied travel-time matrices. The extended three-tier product additionally predicts these matrices and planned service durations from manifest features.

**Scope:** one known depot, one vehicle, an open route (depot to final stop), no guaranteed time-window feasibility, and no live-traffic feed.

## Architecture

```mermaid
flowchart TD
    M["CSV manifest / manual stop input"] --> UI["Streamlit dashboard"]
    J["JSON request"] --> API["FastAPI"]
    UI --> P["Serving predictor: validation and artifact loading"]
    API --> P
    P --> T1["Tier 1 · LightGBM<br/>Pairwise travel-time prediction"]
    P --> T2["Tier 2 · CatBoost<br/>Planned service-time prediction"]
    T1 -->|"Directed N × N travel-time matrix"| T3["Tier 3 · Pointer Actor-Critic<br/>BC → Masked PPO → Best-of-K<br/>2-opt / Or-opt"]
    T3 -->|"Optimized stop sequence"| S["Schedule and route metrics"]
    T1 -->|"Travel costs"| S
    T2 -->|"Per-stop duration vector"| S
    S --> O["Route plan · drive/service estimates · ETA/ETD"]
```

| Tier | Model / method | Output |
| --- | --- | --- |
| **1 · Travel time** | LightGBM (33 features) | Directed pairwise travel-time matrix, seconds |
| **2 · Planned service time** | CatBoost (28 features) | Estimated planned service duration per stop, seconds |
| **3 · Routing** | Pointer Actor-Critic, behavior cloning, masked PPO, Best-of-K and asymmetric 2-opt/Or-opt | Open-route sequence beginning at the depot |

**Zero Service-Time Leakage:** Tier 2 is a logically independent branch for scheduling; its output is never passed into Tier 3. The optimizer uses the Tier 1 travel-time matrix and routing features. For a fixed set of stops and a static service-time vector, adding those durations to the driving time does not change the driving-time-minimizing ordering. The current inference code runs the tiers sequentially; the diagram describes data dependencies, not concurrent execution.

Time-window features are used as inputs, not enforced as hard constraints.

## Verified Benchmarks

The following are the recorded V1 experimental results, not new measurements from the current deployment.

**Dataset:** Amazon Last Mile Routing Research Challenge (ALMRRC) 2021 · 9,184 routes across five US cities · 6,112 model-build routes and 3,072 challenge-evaluation routes. JSON was converted into Parquet; supervised preparation uses a route-level 70/15/15 split with seed 42. The Tier 3 standalone benchmark and the smaller cascading experiment are separate evaluations.

### Supervised models

| Model | Validation MAE | Test MAE | Test R² |
| --- | ---: | ---: | ---: |
| Tier 1 · LightGBM | 45.2112 s | 45.2573 s | 0.9468 |
| Tier 2 · CatBoost | 49.0524 s | 49.1665 s | 0.2960 |

Tier 2 learns the **planned service-time** label from Amazon package information; observed door-to-door dwell duration is not available as a measured target.

### Standalone routing — true matrices, 407 hold-out routes

| Strategy | Mean driving time |
| --- | ---: |
| Nearest Neighbor | 9.3758 h |
| Human driver order | 2.6962 h |
| Behavior-cloned Pointer policy | 2.7952 h |
| PPO Best-of-K | 2.8047 h |
| NN + 2-opt / Or-opt | 2.4651 h |
| **PPO Best-of-K + 2-opt / Or-opt** | **2.3825 h** |

**11.63% less driving time vs. driver order; 74.59% vs. Nearest Neighbor.** These are benchmark results on supplied true matrices, not measured live fleet savings.

### End-to-end cascading check — predicted matrices, 10 test routes

| Measurement | Mean |
| --- | ---: |
| Tier 3 with true matrices | 2.1901 h |
| Tier 1 → Tier 3 with predicted matrices | 2.6588 h |
| Driver order | 2.5067 h |
| **Mean per-route cascading gap** | **+22.18%** |

The separate 10-route check measures how routing quality changes when Tier 3 uses predicted rather than supplied matrices. It is not the 407-route standalone test and should not be combined with it. The gap motivates improving travel-cost learning and re-evaluating the integrated system on a broader held-out population.

## Route Intelligence Dashboard

[Open the live demo](https://optimile.streamlit.app).

- Import a CSV manifest or enter stops manually; choose a supported depot and departure time. Try the included [162-stop evaluation manifest](examples/sample_eval_route.csv) for a functional demo.
- Optimize the sequence and display estimated driving, service and total duration.
- Compare estimated driving time against input order and Nearest Neighbor.
- Inspect the interactive pydeck route map (including fullscreen and stop focus) and export the itinerary.

The public Streamlit deployment runs the predictor directly in-process. The separate FastAPI backend and Docker image are available for local or dedicated-host serving; the API is **not** a separately deployed public endpoint.

## Project Structure

```text
optimile/
├── assets/                     # Project branding
├── data/                       # Raw & processed datasets (ignored)
├── docs/                       # Setup, reproducibility and API reference
├── examples/                   # 162-stop evaluation-route CSV manifest
├── notebooks/
│   ├── tier1/                  # Linear and tree-based travel-time experiments
│   ├── tier2/                  # Planned service-time experiments
│   └── tier3/                  # Behavior cloning, PPO and local search
├── scripts/                    # Evaluation-route CSV export
├── src/
│   ├── prepare_data.py         # Route-level split and Parquet preparation
│   ├── verify_data.py          # Dataset validation
│   ├── inference/              # Feature engineering, three tiers, integration
│   ├── pipeline/               # Configuration, paths, evaluation, MLflow
│   └── serving/                # FastAPI, Streamlit and shared predictor
├── tests/                      # Artifact-free regression and smoke tests
├── workspace/                  # Model artifacts, reports and MLflow (ignored)
├── Dockerfile                  # CPU-only serving container
├── requirements.txt            # Dashboard + API/runtime
├── requirements-serving.txt    # API/runtime
├── requirements-training.txt   # Additional training dependencies
└── .env.example                # Runtime configuration template
```

## Documentation

| Guide | Contents |
| --- | --- |
| [Reproducibility & deployment](docs/reproducibility.md) | Local setup, model artifacts, data preparation, training, evaluation and Docker |
| [API reference](docs/api.md) | FastAPI endpoints and example request |
| [Testing](docs/reproducibility.md#testing) | Regression tests and CI smoke checks |

## Limitations

- V1 is based on historical US delivery data and fixed supported US depot coordinates; it has not been validated for Egypt.
- No live traffic, fleet assignment, capacity-constrained multi-vehicle routing or hard time-window guarantees.
- Planned service duration is an estimated label, not a directly observed dwell time. ETAs are planning estimates.
- The live-demo comparison uses the predicted matrix; it does not establish real-world driving-time savings.
- An independently hosted multi-model backend needs suitable memory and operational monitoring.

## Roadmap

Future development focuses on Egyptian localization (real data where available, calibrated simulation otherwise), reducing cascading error and benchmarking stronger routing baselines, and extending the system with traffic-aware, dynamic multi-vehicle routing and time-window constraints.

## Attribution & License

OptiMile is the DEPI Round 5 machine-learning graduation project. See the [original V1 snapshot](https://github.com/Mostafa-1-Abdo/depi-ml-projects/tree/c4a513a99cfc85072f7c1ded7d6e67ce008d1ab8/optimile) or the [independent project repository](https://github.com/Mostafa-1-Abdo/optimile). Project code: [MIT License](../LICENSE).

**Research data and example manifest:** [2021 Amazon Last Mile Routing Research Challenge Dataset](https://registry.opendata.aws/amazon-last-mile-challenges/), copyright Amazon.com, Inc. or its affiliates. The dataset is licensed under [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). The bundled `examples/sample_eval_route.csv` is an adapted subset (CSV conversion with stop-level package aggregates and placeholder time-window bounds) distributed under the source dataset's terms for noncommercial research and demonstration. It is not covered by the project's MIT license. The source dataset uses obfuscated locations and regenerated identifiers. No Amazon endorsement is implied.
