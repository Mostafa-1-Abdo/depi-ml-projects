<div align="center">

# DEPI Machine Learning Projects

**AI & Data Science · Microsoft Machine Learning Engineer**

[![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![Jupyter](https://img.shields.io/badge/Jupyter-Notebooks-F37626?style=flat-square&logo=jupyter&logoColor=white)](https://jupyter.org/)
[![Scikit-Learn](https://img.shields.io/badge/Scikit--Learn-ML-F7931E?style=flat-square&logo=scikit-learn&logoColor=white)](https://scikit-learn.org/)
[![Docker CI](https://github.com/Mostafa-1-Abdo/depi-ml-projects/actions/workflows/docker.yml/badge.svg)](https://github.com/Mostafa-1-Abdo/depi-ml-projects/actions/workflows/docker.yml)
[![MIT License](https://img.shields.io/badge/License-MIT-blue?style=flat-square)](LICENSE)

</div>

## Overview

This monorepo contains the machine-learning mini project and graduation project developed during the Digital Egypt Pioneers Initiative (DEPI), Round 5.

| Project | Domain | Focus | Status |
| --- | --- | --- | --- |
| [HR Churn](hr-churn/) | People analytics | Employee attrition classification | Completed |
| [OptiMile](optimile/) | Logistics | Hybrid ML-to-RL last-mile route optimization | Graduation project |

## OptiMile

<div align="center">
  <a href="optimile/"><img src="optimile/assets/logo.gif" alt="OptiMile" width="300" /></a>
</div>

OptiMile predicts travel and planned service durations and uses reinforcement learning with local search to optimize single-vehicle delivery sequences. The recorded standalone routing experiment achieved **11.63% lower mean driving time** than driver order on 407 held-out routes using supplied travel-time matrices. This is a research benchmark, not measured fleet savings.

[Project README](optimile/README.md) · [Live demo](https://optimile.streamlit.app) · [Technical documentation](optimile/docs/reproducibility.md) · [API reference](optimile/docs/api.md)

**Post-defense development:** [OptiMile V2](optimile-v2/README.md) is a separate continuation of the project, with multi-vehicle dispatch and an Egyptian simulated road-network pilot. This folder currently contains the stable V2.0.0 snapshot. The original graduation project and its benchmark remain available above. See the [independent repository](https://github.com/Mostafa-1-Abdo/optimile) for release status.

## HR Churn

An employee attrition classification mini project exploring workplace factors and churn risk using Python, Jupyter notebooks and scikit-learn.

[Project README](hr-churn/README.md)

## Repository Structure

```text
DEPI-ML-Projects/
├── .devcontainer/              # Development container
├── .github/workflows/          # OptiMile tests and Docker CI
├── hr-churn/                   # Employee attrition project
│   ├── data/
│   └── notebooks/
├── optimile/                   # Graduation project
│   ├── assets/
│   ├── data/
│   ├── docs/
│   ├── examples/
│   ├── notebooks/
│   ├── scripts/
│   ├── src/
│   ├── tests/
│   └── workspace/
├── optimile-v2/                # Post-defense development snapshot
├── LICENSE
├── requirements.txt           # Streamlit Cloud deployment dependencies
└── README.md
```

## License

Project code is available under the [MIT License](LICENSE). Datasets retain their respective source licenses; see each project's documentation for details.
