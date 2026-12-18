# OptiMile implementation patch — Phase 1

## Updated files
- `src/pipeline/evaluate_e2e.py`
- `src/pipeline/run_pipeline.py`
- `src/serving/app.py`

## Changes
- Removed configured fallback benchmark values from report generation.
- Derive the primary PPO-vs-driver gain from the `PPO_BestOfK_2opt_Oropt` row and `vs_Driver_%` in `tier3_val_benchmark.csv`.
- Derive the mean cascading gap and route count from `Cascading_Gap_%` in `tier3_e2e_tier1_check.csv`.
- Add route-level aggregate metrics from `tier3_route_results.csv`.
- Report missing/unavailable metrics as `null` / `N/A` rather than inventing values.
- Fail clearly on empty or malformed CSV artifacts.
- Fix the Tier 2 Parquet existence check in the pipeline.
- Refresh required-artifact status after optional data preparation.
- Avoid logging missing headline metrics to MLflow.
- Update dashboard KPI labels and formatting to handle unavailable values and read the configured reports directory.

## Validation performed
- Python compilation passed for the updated modules.
- Synthetic CSV integration test passed for metric extraction, route aggregation, JSON report, and Markdown report export.

## Important limitations
- This patch does not yet implement model inference or real route planning. The current predictor remains a preview/no-op and must not be presented as a production route optimizer.
- The primary gain is sourced from the aggregate benchmark CSV row. Confirm the notebook's evaluation split and metric definition before presenting it as a final test-set claim.
- The cascading gap is the arithmetic mean of per-route percentages. If the intended official metric is weighted or computed from total costs, its definition must replace this aggregation.
- MLflow backend unification and model-loading validation remain for the next phase; no existing MLflow store is migrated by this patch.
