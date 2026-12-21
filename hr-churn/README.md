<div align="center">

# HR Churn
### Employee Attrition Analysis & Classification Mini-Project

**A collaborative tabular Machine Learning mini-project exploring workforce attrition drivers through independent, end-to-end EDA, preprocessing, and classification notebooks.**

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)](#quickstart)
[![Scikit-Learn](https://img.shields.io/badge/ML-Scikit--Learn-F7931E?style=flat-square&logo=scikit-learn&logoColor=white)](#workflow)
[![Jupyter](https://img.shields.io/badge/Format-Jupyter%20Notebooks-F37626?style=flat-square&logo=jupyter&logoColor=white)](#project-structure)

</div>

---

## Why HR Churn?

Employee turnover creates direct hiring, onboarding, and productivity costs. Rather than splitting the work into disconnected scripts or a deployment stack, this mini-project lets each contributor tackle the **full tabular ML workflow independently** inside their own notebook:

1. **Audits & Cleans** the raw HR records by checking schema, missingness, duplicates, and dropping constant/ID columns.
2. **Explores (EDA)** feature distributions, skewness, outliers, target imbalance, correlations, and categorical associations.
3. **Preprocesses & Models** employee attrition using leakage-free pipelines, imbalance-aware strategies, and comparative evaluation metrics.

> **Scope Note:** This is a standalone notebook-based mini-project inside `depi-ml-projects`, separate from the main `OptiMile` serving system (no Docker or API deployment).

---

## Workflow

```text
   data/raw/hr_employee_attrition.csv (local)
                      │
                      ▼
       ┌──────────────────────────────┐
       │   Independent Team Notebooks │
       │   hr-churn/notebooks/*.ipynb │
       └──────────────┬───────────────┘
                      ▼
       ┌──────────────────────────────┐
       │ 1. Data Audit & Cleanup      │
       │ 2. EDA & Feature Screening   │
       │ 3. Preprocessing Pipelines   │
       │ 4. Modeling & Comparison     │
       └──────────────────────────────┘
```

| Stage | Focus | Typical Outputs |
| :--- | :--- | :--- |
| **Data Audit** | Schema, missingness, duplicates, constant/ID removal | Clean tabular view ready for analysis (35 raw columns → 31 analytical features) |
| **EDA** | Distributions, skewness, IQR outliers, target imbalance | Correlation heatmaps & categorical association checks |
| **Preprocessing** | Encoding, scaling, outlier handling, feature experiments | Leakage-free `Pipeline` / `ColumnTransformer` setups |
| **Modeling** | Supervised classifiers & cross-validation | Comparative metrics (Precision, Recall, F1-score, ROC-AUC) |

---

## Dataset Overview

- **File:** `hr_employee_attrition.csv` (IBM HR Analytics Employee Attrition dataset)
- **Size:** 1,470 employee records, 35 original columns (no missing values or duplicates)
- **Target:** `Attrition` (`Yes` / `No`, imbalanced binary classification)
- **Data Policy:** Raw data files are excluded from Git via `.gitignore` and kept locally inside `hr-churn/data/raw/`.

---

## Project Structure

```text
hr-churn/
├── data/
│   ├── processed/                   # Processed datasets (ignored via .gitignore; .gitkeep tracked)
│   └── raw/                         # Raw datasets (ignored via .gitignore; .gitkeep tracked)
├── notebooks/
│   ├── aisha_notebook.ipynb
│   ├── mohamed_notebook.ipynb
│   ├── mostafa_notebook.ipynb
│   └── youssef_notebook.ipynb
├── .gitignore
├── requirements.txt                 # Python dependencies for running the notebooks
└── README.md
```

> **Note:** Each contributor maintains an individual notebook under `notebooks/` covering the full workflow; this README documents the shared mini-project scope rather than a single notebook's results.

---

## Quickstart

### 1. Install Dependencies
```bash
git clone <your-repo-url>
cd depi-ml-projects/hr-churn
pip install -r requirements.txt
```

### 2. Place the Dataset Locally
Download `hr_employee_attrition.csv` and save it inside:
```text
hr-churn/data/raw/hr_employee_attrition.csv
```

### 3. Run Any Notebook
Open any `.ipynb` file under `hr-churn/notebooks/` in Jupyter Notebook, JupyterLab, or VS Code and run the cells sequentially.