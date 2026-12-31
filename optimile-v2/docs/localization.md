# V2 localization foundation (experimental)

This is the normalized research and data-intake layer of the simulation-trained V2 pilot. It is not validated on real Egyptian deliveries. V1 continues to use its original station vocabulary, model files, feature schema, checkpoint, dashboard, and documented experimental results. See the [V1 baseline](https://github.com/Mostafa-1-Abdo/optimile/tree/v1.0.0).

## Architecture

```mermaid
flowchart LR
    A["Amazon records / delivery-company CSV"] --> N["Portable manifest + provenance"]
    B["Custom depot registry"] --> N
    N --> Q["Coverage / split audit"]
    C["Provided or network-estimated matrix"] --> M["Labeled directed matrix"]
    N --> E["External matrix research engine"]
    M --> E
    R["Optional reference matrix"] --> E
    E --> G["NN / local search / exact / OR-Tools / optional PPO"]
    G --> V["Same-matrix route scoring and cohort-level reports"]
    N --> S["Training staging"]
    M --> S
    P["Sparse observed travel legs"] --> S
    S --> L["Travel / planned service / observed service tables"]
```

Research inputs, model output, and reference matrices are explicitly distinguished. New depot coordinates are independent of V1 trained station categories. An externally supplied matrix allows Tier 3 or classical methods to be evaluated without either supervised model. The shared asymmetric local-search implementation is retained.

## Installation and first smoke test

For classical benchmarking, use Python 3.12 and the lightweight research stack (not Torch, CatBoost or LightGBM).

```bash
python -m pip install -r requirements.txt
python -m src.localization --help
python -m src.localization benchmark-batch --cases examples/localization/fixture_cases.json --methods input_order nearest_neighbor nn_local_search exact ortools
```

The four-stop handcrafted fixture is for algorithm and reference-recost verification **only**. Its coordinates, costs and driver order do not represent actual delivery operations. It must not be used for model training or described as Egyptian evidence. The exact solver is limited to 12 nodes including the depot; OR-Tools is a time-limited heuristic with an open-route dummy end, not a certified optimum. PPO requires explicit trusted V2 policy artifacts and the optional RL environment.

## 1. Import and audit a manifest

The portable importer supports Amazon-formatted CSV and raw records as well as approved company manifests. The V2-specific product example is [Cairo demo stops](../examples/README.md); its user-facing CSV is loaded from the planner with a separate depot and departure time.

For a new dataset, provide the depot registry explicitly. A registry JSON is a single `depots` array of objects:

| Field | Description |
| --- | --- |
| `code` | Stable station identifier |
| `lat`, `lng` | WGS84 depot coordinate in degrees |
| `region` | Declared source region |
| `node_id` | Optional explicit depot node ID; defaults to `DEPOT_<code>` |

Use the actual approved depot coordinates. A custom JSON registry changes the manifest geography, not model calibration. Train and validate models for any new operational region.

```bash
python -m src.localization import-csv --csv workspace_v2/localization/company_manifest.csv --depots workspace_v2/localization/depots.json --source-kind company --source-name "Approved company pilot" --split unspecified --out workspace_v2/localization/company_route.json
```

CSV requires `stop_id,lat,lng`, and a depot code from a `station_code` column or `--depot-code`. Optional columns are `packages,volume_cm3,max_pkg_volume_cm3,zone_id,has_time_window,tw_start_h,tw_end_h,planned_service_seconds,observed_service_seconds,departure_date,departure_time,departure_timezone`. One file is one route. Blank values stay unknown rather than being silently filled with zero. A pair of zero window bounds from older manifests is classified as unknown bounds, not a usable deadline.

The canonical JSON schema (version 1) consists of a route ID, provenance (`source_kind` and `source_name`), split, depot, stops, optional departure information and optional explicit driver order. Node IDs are unique within each route. Stops exclude the depot. An explicit driver order must start at the depot and contain every node exactly once. Source and split labels are required to be accurate; the validator cannot authenticate real-world provenance.

### Bulk company manifests and temporal holdouts

For a company export containing many routes, add `route_id` and `station_code` to the ordinary manifest columns and group all rows for each route contiguously (sort by route ID first). Each route can optionally carry its own `departure_date`, `split`, and `driver_visit_index` (historical delivery stop order 1 through N, excluding the depot; only provide this when known). Row order is not assumed to be the driver order.

```bash
python -m src.localization import-bulk-csv --csv workspace_v2/localization/company_routes.csv --depots workspace_v2/localization/depots.json --source-kind company --source-name "Approved pilot records" --train-end 2026-01-31 --validation-end 2026-02-28 --output-dir workspace_v2/localization/bulk
```

The dates are illustrative; select cutoffs appropriate to the actual observation period before experiments. Training includes routes through the training cutoff, validation includes the following dates up through the validation cutoff, and test includes later dates. Alternatively use an explicit `split` column and omit both cutoffs. Without either, splits remain unspecified and cannot enter training staging. The importer rejects duplicated non-contiguous route IDs and conflicting route metadata. It writes per-route JSON, `cases.json` and `summary.json` in a new directory, atomically; add each approved matrix or sparse-leg file to the case index before staging. No company data or labels are bundled.

## 2. Import labeled travel times

The canonical matrix format is JSON with:

- `schema_version: 1`
- `node_ids`: exact row and column IDs (depot plus every delivery stop).
- `travel_times_seconds`: square, static, nonnegative directed costs with zero diagonal.
- `source_kind`: `observed`, `provided`, `road_network_estimate`, `model_prediction`, `simulation`, or `fixture`.
- `source_name`: identifier for the actual provider, version and cost scenario.

All directed edges are required for routing; missing/unreachable edges are rejected rather than filled with zero. Order is aligned by identity, not CSV row order. A matrix from a road-network service represents that service's travel-time estimates, not measured ground truth unless independently verified.

A labeled matrix CSV uses the first row for the column IDs and the first column for matching row IDs. Values must already be seconds.

```bash
python -m src.localization import-matrix --csv workspace_v2/localization/road_matrix.csv --source-kind road_network_estimate --source-name "Approved road travel-time source" --out workspace_v2/localization/road_matrix.json
```

The import command does not contact a routing service. Obtain matrices with permission and keep source credentials outside Git.

### Build a matrix using a self-hosted OSRM instance

The optional road-network adapter contacts only an explicit loopback HTTP endpoint, with proxies and redirects disabled. Prepare a dated road extract (for example, an Egyptian OpenStreetMap extract) using a driving profile and run OSRM locally with a table-size allowance of at least 80 coordinates. Keep customer coordinates in the approved environment; this command will not call a public routing API.

```bash
python -m src.localization build-osrm-matrix --manifest workspace_v2/localization/company_route.json --endpoint http://127.0.0.1:5000 --source-name "Egypt OSM extract YYYY-MM-DD, car profile" --block-size 40 --out workspace_v2/localization/road_matrix.json
```

The adapter batches rectangular directed tables and preserves node identity. It rejects unreachable/null edges, invalid responses, and nonzero diagonals rather than silently substituting a straight-line estimate. It labels the result `road_network_estimate` (seconds); this is neither live traffic nor observed delivery performance. Do not use such estimates as if they were independent real-world validation labels. Verify the map extract date and routing profile for any report. The local server/map itself is not bundled; tests use deterministic mock responses.

To process a bounded set of manifests from a bulk import in one command, use:

```bash
python -m src.localization build-osrm-batch --cases workspace_v2/localization/bulk/cases.json --source-name "Egypt OSM extract YYYY-MM-DD, car profile" --max-routes 10 --output-dir workspace_v2/localization/road-pilot
python -m src.localization benchmark-batch --cases workspace_v2/localization/road-pilot/cases.json --methods nearest_neighbor nn_local_search ortools
```

`--max-routes` is required to bound resource use and the report records how many inputs were not processed. It uses the first routes in the index, **not a representative random sample**; make an appropriate input index before testing. The output bundles normalized manifests and corresponding matrices in a new directory. One failure leaves no partial output. Use approved paths under `workspace_v2/` for any company records.

### Amazon raw records

The adapter can extract one keyed record from each of Amazon's route, package, travel-time and optional sequence files; large files are streamed record by record. Use the matching original route ID and split. Package planned service labels are aggregated separately from structural features. Unavailable volume or service features remain null. Time-window flags are retained; heterogeneous package-level deadlines are not fabricated into a stop-level hard constraint.

```bash
python -m src.localization import-amazon --route-id YOUR_ROUTE_ID --routes data_v2/raw/amazon/route_data.json --packages data_v2/raw/amazon/package_data.json --actual-sequences data_v2/raw/amazon/actual_sequences.json --travel-times data_v2/raw/amazon/travel_times.json --matrix-out workspace_v2/localization/amazon_reference.json --split test --out workspace_v2/localization/amazon_route.json
```

Only use `--split test` if the route is part of the original held-out test split. For separate challenge-evaluation inputs, specify `evaluation` and omit unavailable driver labels. The Amazon dataset has its own noncommercial license; check the [source terms](https://registry.opendata.aws/amazon-last-mile-challenges/) before redistribution or commercial use.

## 3. Evaluate the routing engine and cascading error

```bash
python -m src.localization benchmark --manifest workspace_v2/localization/company_route.json --matrix workspace_v2/localization/road_matrix.json --methods input_order nearest_neighbor nn_local_search ortools
```

The optimizer operates on an open route (depot to final stop) with a static directed matrix; no return leg, fleet assignment, live traffic, or hard window feasibility is claimed. The same cost convention is used for all algorithms. OR-Tools uses millisecond-rounded integer costs internally; final scoring uses the original matrix. Runtime is wall clock and PPO's initial use includes checkpoint loading. Peak memory is not currently measured.

For optional PPO research, install `requirements-rl.txt` and provide an explicit trusted V2 policy artifact directory. The policy uses structural and matrix features, never observed service labels or historical driver order. Unknown time-window bounds use the model's zero-bound feature convention, not a guarantee of deadline feasibility.

Example on a normalized company manifest and externally estimated matrix:

```bash
python -m src.localization benchmark --manifest workspace_v2/localization/company_route.json --matrix workspace_v2/localization/road_matrix.json --methods nearest_neighbor nn_local_search ppo --ppo-artifacts-dir workspace_v2/artifacts/tier3/ppo_candidate --out workspace_v2/localization/company_benchmark.json
```

### Diagnose time windows on a fixed route

To evaluate whether an optimized sequence would meet delivery windows, save its `sequence` array from a benchmark result to a separate JSON file, then run:

```bash
python -m src.localization evaluate-schedule --manifest workspace_v2/localization/company_route.json --matrix workspace_v2/localization/road_matrix.json --sequence workspace_v2/localization/route_order.json --service-source planned --out workspace_v2/localization/schedule.json
```

This computes arrival, waiting, service start, service duration, departure, and lateness relative to departure. A known window constrains the **start of service**, not the end; early arrivals wait. Unknown windows and service duration are not silently treated as zero; downstream schedule times become unknown. A known violation is reported even when later stops cannot be evaluated. If intentionally simulating a fixed missing service duration, specify `--assumed-service-seconds` and the output records the assumptions. `--service-source observed` is for retrospective diagnostics only and does not automatically mix planned and observed labels. This is a diagnostic, not hard-window optimization; results are conditional on the supplied matrix and service assumptions.

### Experimental hard time-window baseline

For routes with **explicit known windows or explicit no-window stops** and known planned service, an optional OR-Tools baseline can search for an open single-vehicle route that does not start service late:

```bash
python -m src.localization solve-time-windows --manifest workspace_v2/localization/company_route.json --matrix workspace_v2/localization/road_matrix.json --time-limit-seconds 5 --out workspace_v2/localization/constrained_route.json
```

This is separate from the unconstrained benchmark and optional PPO. Missing planned service may only be replaced by an explicitly declared `--assumed-service-seconds`; unknown window bounds are rejected. It minimizes matrix-based drive time subject to service-start windows, with waiting allowed; a conservative millisecond representation and an independent schedule check guard against accepting late routes. A returned `no_solution_found` is not a proof of infeasibility. It is a time-limited heuristic, does not handle multi-vehicle allocation or live traffic, and is not a claim of measured performance.

### Experimental capacity-constrained multi-vehicle routing

To test a fleet dispatch wave, prepare one normalized manifest containing all eligible delivery stops for a **single shared depot**, a matching complete directed matrix, and a JSON list of vehicle capacities (cubic centimeters). Example **fixture parameters** (not vehicle specifications):

```json
[{"vehicle_id":"vehicle-a","capacity_cm3":1000000},{"vehicle_id":"vehicle-b","capacity_cm3":500000}]
```

```bash
python -m src.localization solve-fleet --manifest workspace_v2/localization/dispatch_wave.json --matrix workspace_v2/localization/dispatch_matrix.json --vehicles workspace_v2/localization/fleet.json --time-limit-seconds 5 --out workspace_v2/localization/fleet_route.json
```

The OR-Tools baseline assigns each stop exactly once, supports different volume capacities and service-start windows, and minimizes total estimated driving time on the static matrix. It independently verifies each candidate route's actual unrounded load, stop coverage, and schedule. Known package volume, planned service (or an explicit fallback), and known/no-window status are required. For an explicitly unconstrained comparison, `--capacity-only` ignores all service/window constraints, but still requires package volume. Output includes assigned stops, each vehicle's volume, capacity utilization, drive time and, when applicable, temporal diagnostics. Unused vehicles remain visible. No depot return, driver shift limit, vehicle fixed cost, weight constraints, multi-depot, split delivery, dynamic traffic, or fleet PPO is implemented; the result is a time-limited heuristic, not proven optimal. Do not turn individual past routes into an artificial dispatch wave without verifying that they could have been planned together.

### Compare fleet results with a simple assignment baseline

For a reproducible, fully local smoke test (all **handcrafted test fixtures**, not Egyptian operations):

```bash
python -m src.localization compare-fleet --manifest examples/localization/fleet_fixture/manifest.json --matrix examples/localization/fleet_fixture/matrix.json --vehicles examples/localization/fleet_fixture/vehicles.json --time-limit-seconds 1
```

This runs the multi-vehicle OR-Tools baseline and a deterministic greedy append heuristic (process earliest known deadlines first; append to the least incremental driving-cost vehicle that can accommodate demand and the service-start window). Both use the same departure, directed matrix, capacity and window assumptions, and verify results independently. The report shows a driving-time comparison only when both methods assigned every stop validly; if either fails, the difference is null. The greedy method is deliberately simple and neither heuristic is guaranteed optimal. If choosing capacity-only, both ignore time windows explicitly. This is one sanity-check case, not a performance conclusion.

### Business impact scenario (not a realized savings claim)

After evaluating the same routes with two methods, calculate the value of the modeled difference in driving time using an explicitly provided *avoidable* operating cost per driving hour. For example, assign a rate using company figures (not an assumed fuel price):

```bash
python -m src.localization estimate-impact --report workspace_v2/localization/company_benchmark.json --baseline-method nearest_neighbor --candidate-method ppo --currency EGP --avoidable-cost-per-drive-hour YOUR_RATE --out workspace_v2/localization/impact.json
```

Replace `YOUR_RATE` with a nonnegative numeric rate justified by the operator. The report uses the same reference matrix for both candidate and baseline if available; otherwise it uses the objective estimates. Pass `--scoring reference` to require independent reference scores. It separates cohorts by dataset split and matrix provenance, preserves negative estimated savings, and shows both totals and the average scenario per route. Optional `--runs-per-period N` extrapolates the average for a single cohort only; the operator must justify representativeness and volume. Fixed salaries, fuel per kilometer, penalties, loading costs and genuine profit are not inferred by this time-only model. Never describe results on estimated or fixture costs as confirmed savings.

### Audit a case bundle before training or benchmarking

```bash
python -m src.localization audit-cases --cases workspace_v2/localization/training_cases.json --fail-on-invalid --out workspace_v2/localization/readiness.json
```

The report checks manifest and matrix identity, duplicate routes, sparse-vs-complete matrix coverage, evidence-labeled travel/service targets, structural PPO input coverage, window/known service readiness, and overlapping dates across train/validation/test. Grouped counts preserve each source/region/split separately. Invalid cases are reported; `--fail-on-invalid` returns a nonzero exit code after writing the report. An overlap is a review flag, not automatically evidence of leakage if the split was intentionally spatial rather than temporal. A structurally ready case is not proof of data authenticity, license compliance or model generalization.

## 4. Stage data for future supervised training

This is an interchange/staging step; no model is trained and no V1 artifact is overwritten. Prepare a JSON case index. Each item requires a normalized `manifest` path and optionally **either** a complete `matrix` or a sparse `legs` CSV. Paths are relative to the index.

Sparse legs require `from_stop_id,to_stop_id,travel_time_seconds,source_kind,source_name`. Each row must be an explicitly labeled directed edge within the route; absent edges remain absent. This is useful when a company provides actual GPS-derived legs but no full pairwise cost matrix.

Before staging, assign route-level train/validation/test splits using a documented protocol. Preserve the original Amazon holdout and any company test period. The staging CLI rejects `evaluation` and `unspecified` splits, duplicate route identities, toy fixtures and model-prediction labels. Full validation/test matrices are never randomly sampled. If training sampling is requested, known driver transitions are retained in addition to seeded random edges per origin.

```bash
python -m src.localization stage-training --cases workspace_v2/localization/training_cases.json --output-dir workspace_v2/localization/staging --max-pairs-per-origin 15 --seed 42
```

Outputs: `travel_pairs.csv`, `planned_service_stops.csv`, `observed_service_stops.csv`, `summary.json`. They retain route/source/split identity and label provenance and never blend planned and observed service labels. Data outputs under `workspace_v2/` are ignored by Git. No automatic fitting, leakage-prone aggregates or imputation are performed. The next data-specific task is to select eligible sources, design temporal/spatial splits, fit features on training data only, and create dataset-specific model artifact metadata. Do not apply the V1 model simply by replacing the depot map.

## 5. Local research API

The separate research API uses only classical methods and explicit matrix inputs. It does not modify the existing dashboard or public API. To run locally:

```bash
python -m uvicorn src.serving.research_api:app --host 127.0.0.1 --port 8001
```

Swagger UI: http://127.0.0.1:8001/docs. POST `/benchmark` with JSON keys `manifest` and `matrix` containing normalized objects, optional `reference_matrix`, and optional `methods` (classical only). `POST /schedule` accepts the same `manifest` and `matrix`, plus a `sequence` array returned by `/benchmark`, optional `service_source` and optional `assumed_service_seconds`; it produces temporal diagnostics without contacting a routing service. `/health` identifies the artifact-free experimental scope. PPO/OR-Tools remain explicit offline CLI tasks. The API is not deployed and lacks public-service authentication, rate limiting and production load validation.

## Next: evidence before tuning

See [Egyptian data intake and evaluation plan](egypt-data-intake.md). Do not confuse the toy fixtures with locally calibrated synthetic data. Data access, permissions, coverage, labels, realistic route matrices, and a credible holdout define the next V2 milestone.
