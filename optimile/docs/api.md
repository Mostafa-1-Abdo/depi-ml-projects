# API Reference

OptiMile V1 exposes the same three-tier inference pipeline through FastAPI for local or dedicated-host serving. It is separate from the public Streamlit demo, which calls the shared predictor in-process.

For installation, model artifacts and local API launch, see [Quickstart](reproducibility.md#quickstart). For CPU-only Docker deployment, see [API container](reproducibility.md#api-container).

## Endpoints

| Method | Endpoint | Description |
| --- | --- | --- |
| GET | `/health` | Checks presence of serving artifacts; not a model-accuracy or warmup guarantee |
| GET | `/stations` | Lists supported US depot stations |
| GET | `/routes` | Lists routes in the optional local route cache |
| POST | `/predict/route` | Optimizes custom stops; one supported depot, 1–250 delivery stops |
| POST | `/predict/by-id` | Optimizes a route from the optional cache |
| GET | `/metrics/e2e` | Returns the saved offline evaluation report, if present |

## Example request — `POST /predict/route`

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
