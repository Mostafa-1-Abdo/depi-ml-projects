# DEPI Machine Learning Projects Repository

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![Jupyter](https://img.shields.io/badge/Jupyter-Notebooks-F37626?style=flat-square&logo=jupyter&logoColor=white)](https://jupyter.org/)
[![Scikit-Learn](https://img.shields.io/badge/Scikit--Learn-ML-F7931E?style=flat-square&logo=scikit-learn&logoColor=white)](https://scikit-learn.org/)
[![DEPI](https://img.shields.io/badge/Program-DEPI-0A66C2?style=flat-square)](#overview)

## Overview

This repository serves as a centralized monorepo containing two machine learning projects developed under the **Digital Egypt Pioneers Initiative (DEPI)**. It includes a mini project focused on Human Resources Analytics (`hr-churn`) and a capstone graduation project delivering an end-to-end ML-to-RL last-mile route optimization system (`optimile`).

---

## Portfolio Projects

| Project | Domain | Scope | Tech Stack | Status |
| :--- | :--- | :--- | :--- | :--- |
| **[`hr-churn`](./hr-churn)** | HR Analytics | Mini Project | Python, Scikit-learn, Classification | Completed |
| **[`optimile`](./optimile)** | Logistics & Supply Chain | Graduation Project | **LightGBM** (Tier 1), **CatBoost** (Tier 2), **PPO + 2-opt/Or-opt** (Tier 3), FastAPI, Streamlit, Docker, GitHub Actions CI | Completed & CI Verified |

### Project Highlights

- **[`hr-churn`](./hr-churn):** Employee attrition intelligence predictor built to analyze workplace factors and classify churn risk.
- **[`optimile`](./optimile):** Three-tier open-route last-mile delivery optimization system:
  - **Tier 1:** Pairwise travel-time matrix prediction (**LightGBM**).
  - **Tier 2:** Stop-level service/dwell estimation (**CatBoostRegressor**).
  - **Tier 3:** Sequence optimization with ETA/ETD scheduling (**PPO_BestOfK_2opt_Oropt**).
  - **Serving & MLOps:** FastAPI REST backend, interactive Streamlit Route Intelligence dashboard, production `Dockerfile`, and automated Docker build verification via GitHub Actions.

---

## Directory Architecture

```text
DEPI-ML-Projects/
├── .github/workflows/docker.yml   # Automated Docker build CI for OptiMile
├── hr-churn/                      # Mini Project: Employee Attrition Predictor
│   ├── data/
│   ├── notebooks/
│   ├── .gitignore
│   ├── requirements.txt
│   └── README.md
├── optimile/                      # Graduation Project: Last-Mile Route Optimization
│   ├── assets/
│   ├── data/
│   ├── notebooks/
│   ├── scripts/
│   ├── src/
│   ├── .dockerignore
│   ├── .gitignore
│   ├── Dockerfile
│   ├── requirements-serving.txt
│   ├── requirements.txt
│   └── README.md
└── README.md