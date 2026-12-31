# OptiMile V2 public demo deployment

The same V2 FastAPI server serves the HTML/JavaScript UI and route APIs. No
separate frontend host, DNS domain, Streamlit, GPU, or PyTorch is required.

## Free-tier demo on Render

Use the V2 branch, not the original DEPI main branch. Choose a **Free** Docker
Web Service or the provided `render.yaml` Blueprint. If the host requires
payment verification or a paid plan, do not continue without the owner's
approval. Free instances may sleep and a cold start can take time.

The hosted demo uses only the checksum-pinned original V2 synthetic runtime
bundle. During build, the downloader selects the road graph, offline basemap,
demo manifests and matrices, trained champion models and small metrics
reports. It does **not** install processed training data, Torch checkpoints,
MLflow databases or local virtual environments. The URL must be a trusted
public HTTPS download of the original owner-provided V2 ZIP.

Environment:
- `OPTIMILE_PUBLIC_DEMO=1`: restrict public demo to one concurrent planning
  request, disable raw inference and direct traffic access by default, and label the UI.
- `OPTIMILE_DEMO_BUNDLE_URL`: direct HTTPS download for the original V2 local bundle.
- `OPTIMILE_DEMO_BUNDLE_SHA256`: `d6826d18b3b7f2cb7279d04c348a8fb877aa960c1bcf9b3dbda5cfa8306e522b`.
- Health check: `/ready` confirms model and road/demo data presence.
- Server listens on the host's `PORT` (default 8000), with one worker.

Hosted live traffic is optional. To enable it, add a dedicated free-tier TomTom
key as a **sealed, server-only variable** `OPTIMILE_TOMTOM_KEY`, set
`OPTIMILE_PUBLIC_LIVE_TRAFFIC=1`, and mount a small persistent volume at
`/var/lib/optimile-traffic` with
`OPTIMILE_TRAFFIC_BUDGET_PATH=/var/lib/optimile-traffic/budget.json`.
Without all three, the demo stays on static estimates. Manual refresh is
disabled on hosted demos; all visitors share at most one set of eight probes
per ten minutes and a persistent 960-probe cap per UTC month. Only timestamps
and counts are written to the traffic ledger, not provider data or credentials. Reserving
budget before requests prevents restarts and failed calls from refunding quota.
The provider's own free-account safeguards remain essential. Local behavior is unchanged. Public demo visitors should use fictional data
only; there is no login, durable database, or production-grade tenant isolation.
Active dispatch sessions remain in volatile memory. Browser-local offline
dispatches can recover from restart/sleep using a signed checkpoint valid for
72 hours. Only a generated private signing key (`.dispatch-recovery.key`,
32 bytes) is persisted alongside the traffic ledger, not delivery records.
Do not remove this key while users have an active offline dispatch. If there
is no writable persistent runtime directory, in-process recovery works but
restart may invalidate the checkpoint; the browser retains exportable local
progress in either case. Recovery tokens are bearer credentials bound to the
original signed state; current live revisions cannot be overwritten by older
tokens. Authentication, permanent anti-replay after complete server-state loss,
and multi-device collaboration are outside this simulation pilot's scope.
Dispatch API responses are marked no-store; the service worker caches only
the versioned app shell, public catalog and bundled Cairo basemap. When
changing shell assets, bump the cache version in `src/serving/v2_web/sw.js`.
The service worker installs the entire new shell before activating it.
The OSM
cartography is attributed to OpenStreetMap contributors under ODbL 1.0;
no real courier performance or complete traffic coverage is claimed.

For any Docker-compatible host the same configuration works. Local development
can continue without the deployment build arguments using the existing
`data_v2` and `workspace_v2` bundle.

After deployment check `/ready`, open the URL, run Optimize on a demo, Start
dispatch, Complete next stop, and verify the routes and timing. Do not describe
a deployment as working until these checks pass on the hosted URL.
