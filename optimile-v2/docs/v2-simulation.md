# OptiMile V2 · Egypt simulation pilot

This isolated pilot is **not** a measured Egyptian logistics deployment. All orders, parcel details, service times, traffic variability and simulated driver sequences are fictional. Stop locations and directed road connectivity come from the public OpenStreetMap network for central Cairo (Geofabrik, 2026-12-01 snapshot, ODbL). No paid maps, external runtime API or customer addresses are required. Transport for Cairo observed public-transport speeds (CC BY 4.0) are contextual, not courier labels. V1 remains untouched.

## Start locally

**Fastest on Windows:** extract the updated bundle into the repository root, then double-click `Start-OptiMile-V2.bat`. Alternatively run `py -3.12 scripts/start_v2.py`. The launcher checks the local files, creates a separate V2 environment, installs requirements if needed, starts the loopback server and opens the browser. Use `--full` for the optional research packages, `--port 8001` for an alternate port, or `--no-browser` to suppress opening a window. It does not transmit delivery data or retrain models.

Manual setup with Python 3.12 in the repository root (Windows PowerShell):

```powershell
git fetch origin
git switch feat/v2-localization-foundation
git pull --ff-only origin feat/v2-localization-foundation
py -3.12 -m venv .venv-v2
.\.venv-v2\Scripts\python.exe -m pip install -r requirements.txt
```

Download the V2 local bundle from the project's existing Drive folder; extract it **into the repository root**. It creates separate `data_v2/` and `workspace_v2/` folders. Do not replace V1's `data/` or `workspace/`. If you already extracted an earlier bundle, copy the new `cairo_basemap.json.gz` into `data_v2/raw/` or re-extract the updated ZIP. Only use trusted joblib and torch artifacts created for this experiment.

```powershell
.\.venv-v2\Scripts\python.exe -m uvicorn src.serving.v2_api:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000/ in your browser. No API key. The default product interface does not expose model names or research metrics. The appearance control switches between a consistent light and dark map-first layout with the supplied original PNG logos and sampled brand blue. The animated GIF and complete original PNGs remain available; the header shows the compact wordmark without cropping the truck. Both themes place the same summary below the map: total fleet duration (sum of estimated vehicle duty times, including driving, service and waiting), total driving time, total service time, latest expected completion clock, assigned stops and active vehicles. Open http://127.0.0.1:8000/research only for the separate research workspace. Choose a demo dispatch, import delivery CSV, or create your own dispatch directly on the map. The initial map shows the selected locations with no connected routes or model execution. Select Optimize routes to calculate the plan. Each vehicle starts drawing at the depot together; its route grows along actual road geometry and numbered stops appear sequentially at the snapped road coordinates. The animation is illustrative, not live vehicle tracking. Automatic motion respects reduced-motion preferences; the optional Replay button explicitly plays the drawing again. In manual mode, place the depot then add and drag delivery pins; edit parcel volumes and local clock windows in the draft table. Choose the number of vehicles. Expand Capacity & delivery windows for shared or individual capacity and optional hard windows. Inspect arrival clock times, service/waiting diagnostics, vehicle filtering and map popups; export CSV or JSON, or explicitly save a completed dispatch in the current browser for later review. Saved plans remain in browser storage until removed; they are not uploaded or synced. Avoid storing sensitive shipments on a shared device. An optional time-cost estimator uses only a user-entered EGP-per-vehicle-hour assumption. Leaflet provides real zoom, pan, stop popups, vehicle filtering, fit-to-route, and full-screen map with a dedicated exit button (or Escape). The Street layer requests OpenStreetMap raster tiles only for the visible viewport (best-effort; no API key, no tile prefetch). The Offline layer renders the bundled labelled Cairo basemap directly from the same Geofabrik PBF snapshot, including real road names, neighborhoods, roads and public cartographic features. It requires no external calls. Browse the wider map with Street in every input mode; the dashed outline in CSV and On map marks the bounded central Cairo service area. The selected Street/Offline layer is preserved while planning, and opening a saved custom dispatch uses Offline. Street sends ordinary map viewport tile requests, not stop records. Offline street coverage is local to Cairo. Reset routes clears the computed paths and metrics without losing selected deliveries, fleet settings or saved dispatches. Online availability is not guaranteed; automatic fallback retains the local map. See [OSMF tile usage policy](https://operations.osmfoundation.org/policies/tiles/) and [Leaflet](https://leafletjs.com/). Neither layer is live traffic or turn-by-turn navigation. For single-vehicle catalog routes, the optional Compare simulated driver button under Schedule breakdown toggles the synthetic-driver road path; it is not a measured operating comparison. The local CSV mode includes a generated sample and lets you select a new file, depot and dispatch time. CSV fields: stop_id, lat, lng, packages, volume_cm3, max_pkg_volume_cm3, and optional paired tw_start_h/tw_end_h (relative to departure). No personal data is needed, and the local API does not persist inputs. Snap distance must be within 150 m of the bundled central Cairo network; 100 stops maximum. There is no synthetic-reference or measured-savings metric for custom inputs. Hard windows and fleet solve using OR-Tools; PPO and other candidates remain research alternatives for unconstrained single-vehicle open routes. Capacity is a volume constraint only. Automatic capacity is a convenience estimate; explicit per-vehicle capacities are enforced by the solver. A single-vehicle plan can also enforce an explicit capacity. If hard windows are off, fleet arrival estimates and lateness are diagnostics rather than enforced guarantees. Fleet comparisons with one synthetic driver are intentionally not made.

The local basemap is independently generated from named OSM ways and nodes with `python -m src.simulation.export_basemap --pbf egypt-261201.osm.pbf --output data_v2/raw/cairo_basemap.json.gz`. This requires optional osmium. The generated geographic database is ODbL 1.0, attributed to OpenStreetMap contributors and Geofabrik; the application code remains MIT. The basemap is a wider cartographic view, not a claim of routing support across the whole city. The API includes `/health`, `/api/v2/dispatch/catalog` (minimal product catalog), `/api/v2/dispatch/preview/{route_id}` and `/api/v2/dispatch/custom-preview` (input points only, no model inference), `/api/v2/catalog` (research catalog), `/api/v2/basemap`, `/api/v2/metrics`, `/api/v2/plan`, `/api/v2/custom-plan`, `/api/v2/template`, `/predict` and interactive `/docs`. Bind to loopback only. Authentication, production load and security are not implemented.

The lightweight requirements file suffices for the validation-selected champions and classical solvers. For model training or MLflow install **requirements-training.txt**. For optional PPO inference/training install **requirements-rl.txt** into the same separate V2 virtual environment.

For macOS/Linux use `python3.12 -m venv .venv-v2` and `./.venv-v2/bin/python` in place of the Windows interpreter path.

## V2 workspace layout

```
data_v2/
  raw/
    cairo_osm_road_graph_odbl.npz
    cairo_basemap.json.gz  # labelled ODbL cartography; optional online-independent map
    egypt_sim_pilot/
      metadata.json
      manifests/
      matrices/
      road_baselines/
      packages.jsonl
  processed/
    dataset_01/
      tier1/
      tier2/
workspace_v2/
  artifacts/
    tier1/     best_model.joblib, benchmark.*
    tier2/     best_model.joblib, benchmark.*
    tier3/     best_strategy.json, benchmark.*, ppo_candidate/
  reports/
  mlflow.db
  mlruns/
```

The initial pilot used a chronological 112/24/24 route train/validation/test split over 160 routes, 2,982 stops and 4,630 synthetic parcels. Supervised features use only independent road-network estimates and known input features. Candidate selection uses validation MAE, and routing strategy selection uses validation simulated-reference cost. Numbers on the test partition are developmental simulation evidence; further validation on independent real records is required.

* Tier 1 compares linear, tree, neural and kernel methods plus road-estimate and median baselines.
* Tier 2 compares linear, tree, neural and kernel methods plus planned-service and median baselines.
* Tier 3 compares nearest neighbor, local-search variants, OR-Tools and a newly trained synthetic BC + PPO pointer policy, against simulated driver order.
* Separate experiments and reports prevent contamination of V1's MLflow tracker.

The original experiment per-model validation/test scores are in the bundled reports. To inspect the tracking database after moving the bundle, run:

```powershell
.\.venv-v2\Scripts\python.exe -m src.simulation.relocate_mlflow --workspace workspace_v2
.\.venv-v2\Scripts\python.exe -m mlflow ui --backend-store-uri sqlite:///workspace_v2/mlflow.db --host 127.0.0.1 --port 5000
```

Open http://127.0.0.1:5000. The relocation script updates V2 local artifact URIs and preserves a backup; original V1 tracking is never touched.

## Repeat a new experiment

```powershell
.\.venv-v2\Scripts\python.exe -m src.simulation.run_pipeline --dataset data_v2/raw/egypt_sim_pilot --workspace workspace_v2_repeat --processed-dir data_v2/processed/dataset_repeat --seed 42
```

The CLI refuses to overwrite an existing workspace. Reproduction can vary slightly across software/hardware and OR-Tools time-limited search. Use the packaged artifact checksums to reproduce the initial served state. For exact versions see `requirements-training.txt` and `requirements-rl.txt` and `workspace_v2/reports/environment.json`.

## Further synthetic quality checks

Run the contextual speed audit over the fixed pilot and the independent-seed/larger-route check (requires full optional RL dependencies). These scripts never select or replace the initial champion artifacts.

```powershell
.\.venv-v2\Scripts\python.exe -m src.simulation.speed_audit --dataset data_v2/raw/egypt_sim_pilot --graph data_v2/raw/cairo_osm_road_graph_odbl.npz --output workspace_v2/reports/speed_audit_repeat.json
.\.venv-v2\Scripts\python.exe -m src.simulation.stress_test --graph data_v2/raw/cairo_osm_road_graph_odbl.npz --artifact-root workspace_v2/artifacts --output-dir workspace_v2/stress_repeat
```

## Optional UI acceptance checks

Developers can run `python scripts/check_v2_browser.py` after installing Playwright into a separate development environment and installing its browser. The script exercises actual local product interactions, including the named offline map, pre-optimization unconnected stops, progressive route drawing, full-screen exit, manual and imported stops, unequal fleet capacities, cost estimates, CSV/JSON export, locally saved dispatches, product/research separation, and mobile layout. Online tile switching is mocked so the test does not consume the public OSM service. Use `--chromium-path` if supplying an existing Chromium executable. No Playwright dependency is needed for customers.

## Limitations / next step

The network is bounded and lacks complete access/turn restrictions. Optional sampled live congestion is available, not complete coverage. Generated labels depend on simulator assumptions; models fitting those labels do not prove actual operational accuracy. The synthetic driver is a stochastic heuristic, not a human baseline. Real-company validation should use anonymized actual route, traffic, parcel, and completion data, an independent temporal holdout and comparisons against dispatch policies. Field validation, comprehensive traffic coverage and additional operational constraints are future work.

## Dynamic dispatch (checkpoint pilot)

After optimizing up to 100 stops, select **Start dispatch** below the map. The server reuses the exact already-computed routes, schedules and geometry from a recent matching plan when traffic is unchanged. An expired plan, changed input or new traffic snapshot triggers a new optimization. Prepared results are volatile, bounded to 16 and expire after 30 minutes. The original plan remains intact; the active simulation opens a separate set of controls in the same map workspace.

- Choose a vehicle and select **Complete next stop** to advance that vehicle's simulated clock to its estimated service completion and place its current checkpoint at the delivered stop. Completed stop numbering is retained; the next stop continues the sequence. Completion consumes the already-planned leg immediately, preserving remaining ETAs and trimming geometry at the checkpoint. New orders, cancellations and traffic updates trigger optimization, not delivery completion alone. Other vehicles retain their own reported checkpoints. This is an explicit checkpoint simulation, not continuous vehicle/GPS tracking or a synchronized fleet clock.
- Open **Manage orders**. Select a vehicle, choose a point on the map (the crosshair cursor switches on while choosing, then a preview pin and clear selection confirmation mark the chosen location), supply parcel volume/count and optional parcel/window details, then **Add delivery**. If largest-parcel volume is omitted, equal-sized parcels are estimated. The cancellation list displays the current route number and stable delivery ID. New parcels are assumed already available on that vehicle; pickup trips and transfers are not modelled. Existing deliveries stay with the vehicle carrying them. Cancellation removes its remaining visit, but its parcel still occupies capacity until unloading (not modelled). Completed stops cannot be cancelled or assigned again.
- For intentional developer testing only, open `http://127.0.0.1:8000/?traffic_test=1` and then **Traffic conditions → Test simulated congestion**. The normal product screen hides these controls. Choose a point inside the supported Cairo area, radius and time multiplier. This optional test is separate from genuine live traffic. The simulation increases the actual underlying directed road-edge costs in that area, recalculates shortest paths, and adds the extra network travel delay to the simulation-trained Tier 1 estimate. Tier 2 service estimates and time-window offsets are recalculated at each vehicle's checkpoint clock. Tier 3 re-optimizes its remaining stops using the updated estimates. Map paths use the same traffic-adjusted road weights. Some stops may retain their order or even avoid the congested roads entirely: a different route is not required when the existing order remains better. Capacity and optional hard service-start windows remain constraints. A rejected edit leaves the prior plan visibly unchanged, rather than silently dropping deliveries or relaxing constraints.
- The summary describes **remaining**, not original, drive/service/duty duration. **Return to planner** discards the volatile session and restores the original plan. Session memory is bounded to 12 active sessions with two-hour inactivity expiry (four-hour absolute limit); a server restart loses the active simulation. Saved original dispatches remain unchanged.

### Optional real-time traffic probe

The default is free local simulation; no traffic provider account is needed. The optional TomTom Traffic Flow Segment Data adapter is disabled until the operator configures a free-tier key. Check the current [provider terms](https://docs.tomtom.com/legal/terms-and-conditions), [pricing](https://docs.tomtom.com/pricing), [Egypt coverage](https://docs.tomtom.com/traffic-api/documentation/tomtom-maps/v1/product-information/market-coverage) and [Flow Segment Data API](https://docs.tomtom.com/traffic-api/documentation/tomtom-maps/v1/traffic-flow/flow-segment-data) before enabling. Only use a plan whose license permits this derived routing use, no paid key. Do not commit or paste an API key into a page, report, screenshot, or chat.

In the same Git Bash terminal where you start the local server, set the key without printing it:

```bash
read -rsp 'TomTom API key: ' OPTIMILE_TOMTOM_KEY; echo
export OPTIMILE_TOMTOM_KEY
./.venv-v2/Scripts/python.exe -m uvicorn src.serving.v2_api:app --host 127.0.0.1 --port 8000
```

When the key is configured, **Optimize routes** automatically uses the current live traffic snapshot for the initial Tier 1 cost matrix and Tier 3 optimization; no key means static estimates. All plans and active dispatches in the local server share one ten-minute cache. Repeated Optimize and Start dispatch reuse it without new provider calls. The active planner or the active dispatch refreshes automatically every ten minutes while its page is visible. **Refresh now** is optional: a visible seconds countdown disables the button for one minute after the last provider request. The browser sends a local status tick; the server enforces timing, so early ticks never use provider requests. Hidden tabs, closed tabs, reset plans, completed dispatches and disabled live mode do not trigger automatic provider requests. Starting a dispatch carries over live mode; switching it off uses static estimates, not a claim that road congestion has disappeared. Optional developer-only test scenarios also switch off live mode. Each refresh uses up to eight public-road probes spread across the covered city area, with a 60-second manual cooldown and a process-local 960-probe monthly cap (about 20 hours of ten-minute refreshes). Provider free-account limits are the ultimate safeguard; no retries or paid subscription. No shipment addresses, stop IDs, or customer records are sent. Valid responses are matched by distance and direction against local road geometry, with low-confidence/unmatched segments ignored. Other roads retain static estimates; the map uses the modified graph for the remaining route. The interface labels source, snapshot timestamp, probe count and matched-edge count, not complete city coverage. Snapshots older than fifteen minutes cannot be used to replan; refresh or switch to static estimates first. On live updates, existing stop sequences are retained if the driving-time change is smaller than the greater of 60 seconds and 5%; a feasible existing order is only replaced when the new order saves at least 30 seconds or 2% (whichever is greater), or when required time windows demand reordering. Planner refresh retains a feasible existing fleet assignment and stop sequence unless the newly optimized plan improves estimated driving by at least 30 seconds or 2% (whichever is greater). Geometry and ETAs always use the new traffic costs. Reported closures forbid unreachable directed legs; open routes may still be feasible when the reverse leg is unavailable. Failed refreshes keep the last snapshot, report the failure, and wait for the next scheduled attempt; exhausted quota stops auto-refresh. The timestamp is **now**, even when applying a live snapshot to a replay of an older simulated dispatch. This sampled prototype has not been field-calibrated: the baseline predictor already learns synthetic time-of-day effects, and the added road-delay delta is a heuristic, not retraining or validated live ETA. No live traffic responses are persisted to files.

Provider authentication, live coverage and applicable license must be validated on a real authorized key before claiming live operation. Run the local end-to-end browser checks with `python scripts/check_dynamic_browser.py` and `python scripts/check_live_traffic_browser.py`. The latter mocks the provider and proves the initial optimize, shared cache, manual countdown, automatic refresh and carried-over live mode. Tests use mocked provider responses only, and the existing local synthetic dataset and model bundle are not changed. Full continuous fleet tracking, real-time vehicle GPS events, transfer/pickup logistics, and traffic time-dependent routing beyond a single snapshot remain future work.
