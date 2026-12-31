"""Optional real-browser acceptance checks for the local V2 product.

Requires Playwright and the local V2 bundle, not a browser package for customers.
The test deliberately blocks OSM tile requests to prove the actual labelled
offline map works, then mocks a successful tile response to exercise switching.
It never downloads map tiles from the public service.
"""

from __future__ import annotations
import argparse
import base64
import csv
import io
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
TRANSPARENT_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII="
)


def check(chromium_path=None, port=8765, screenshot_dir=None):
    from playwright.sync_api import sync_playwright

    address = f"http://127.0.0.1:{port}"
    log = tempfile.TemporaryFile()
    server = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "src.serving.v2_api:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        cwd=ROOT,
        stdout=log,
        stderr=subprocess.STDOUT,
    )
    try:
        for _ in range(80):
            try:
                with urlopen(address + "/health", timeout=1) as r:
                    if r.status == 200:
                        break
            except OSError:
                time.sleep(0.25)
        else:
            raise RuntimeError("Local server did not start.")
        with sync_playwright() as playwright:
            options = {"headless": True}
            if chromium_path:
                options.update(
                    executable_path=chromium_path,
                    args=["--no-sandbox", "--no-zygote", "--disable-dev-shm-usage"],
                )
            browser = playwright.chromium.launch(**options)
            page = browser.new_page(
                viewport={"width": 1440, "height": 1250}, accept_downloads=True
            )
            issues = []
            tiles = []
            product_requests = []
            page.on("pageerror", lambda error: issues.append(str(error)))
            page.on(
                "request",
                lambda r: (
                    tiles.append(r.url)
                    if "tile.openstreetmap.org" in r.url
                    else product_requests.append(r.url)
                ),
            )
            pattern = "https://tile.openstreetmap.org/**"
            page.route(pattern, lambda route: route.abort())

            def solved():
                page.wait_for_function(
                    "document.getElementById('notice').textContent.includes('Dispatch plan generated')",
                    timeout=90000,
                )

            def shot(name):
                if screenshot_dir:
                    page.screenshot(
                        path=str(Path(screenshot_dir) / name), full_page=True
                    )

            if screenshot_dir:
                Path(screenshot_dir).mkdir(parents=True, exist_ok=True)
            page.goto(address, wait_until="domcontentloaded")
            page.wait_for_function(
                "document.getElementById('map-wrap').dataset.routeState === 'preview'"
            )
            page.wait_for_selector(".local-map-label")
            assert page.locator(".unassigned-pin").count() > 2
            assert not page.locator("#kpis").is_visible()
            assert not any(u.endswith("/api/v2/plan") for u in product_requests)
            shot("00_initial_preview.png")
            page.evaluate("""() => {
              window.routeStates = [];
              window.routeStateTimes = [];
              const map = document.getElementById("map-wrap");
              new MutationObserver(() => {
                window.routeStates.push(map.dataset.routeState);
                window.routeStateTimes.push([map.dataset.routeState, performance.now()]);
              }).observe(map, {attributes:true, attributeFilter:["data-route-state"]});
            }""")
            page.locator("#run").click()
            solved()
            page.wait_for_function("""() => {
              const count = document.querySelectorAll(".map-pin.stop-pin[data-order]").length;
              return count > 0 && count < 25 &&
                document.getElementById("map-wrap").dataset.routeState === "animating";
            }""")
            assert page.locator(".unassigned-pin").count() > 0
            assert page.evaluate("""() => {
              const byVehicle = {};
              for (const pin of document.querySelectorAll(".map-pin.stop-pin[data-order]"))
                (byVehicle[pin.dataset.vehicle] ||= []).push(Number(pin.dataset.order));
              return Object.values(byVehicle).every(orders => orders.sort((a,b)=>a-b).every((n,i)=>n===i+1));
            }""")
            shot("00b_routes_in_progress.png")
            page.wait_for_function(
                "document.getElementById('map-wrap').dataset.routeState === 'complete'"
            )
            assert "animating" in page.evaluate("window.routeStates")
            times = page.evaluate("window.routeStateTimes")
            started = next(t for state, t in times if state == "animating")
            completed = next(t for state, t in times if state == "complete" and t > started)
            assert completed - started >= 2700, (started, completed)
            assert page.locator(".unassigned-pin").count() == 0
            assert page.locator("#metric-total").inner_text() != "—"
            assert page.locator("#metric-service").inner_text() != "—"
            assert page.locator("#metric-stops").inner_text() == "25"
            page.wait_for_selector(".local-map-label")
            assert page.locator("#map-wrap").get_attribute("data-mode") == "offline"
            assert page.locator(".local-map-label").count() > 5
            assert page.locator(".route-marker").count() > 2
            assert all(
                word not in page.locator("body").inner_text()
                for word in [
                    "LinearSVR",
                    "Lasso",
                    "OR-Tools",
                    "PPO",
                    "Model laboratory",
                ]
            )
            assert not any(
                "/api/v2/metrics" in u or u.endswith("/api/v2/catalog")
                for u in product_requests
            )
            assert ":" in page.locator("#metric-finish").inner_text()
            shot("01_named_offline.png")
            # Test online-provider interaction against one local mock image. This
            # checks the switching contract, not public-provider reachability.
            page.unroute(pattern)
            page.route(
                pattern,
                lambda route: route.fulfill(
                    status=200, content_type="image/png", body=TRANSPARENT_PNG
                ),
            )
            page.locator("#street-map").click()
            page.wait_for_function(
                "document.getElementById('map-status').textContent.includes('Street basemap')"
            )
            assert page.locator("#map-wrap").get_attribute("data-mode") == "street"
            page.locator("#offline-map").click()
            page.locator("#schedule-details summary").click()
            page.locator("#baseline").click()
            assert page.locator("#baseline").get_attribute("aria-pressed") == "true"
            page.locator("#stops-table tr").first.click()
            page.wait_for_selector(".leaflet-popup")
            page.locator("#fit").click()
            page.locator("#fullscreen").click()
            page.wait_for_function(
                "document.getElementById('fullscreen').getAttribute('aria-pressed') === 'true'"
            )
            assert page.locator("#map").bounding_box()["width"] > 1300
            page.locator("#fit").click()
            page.locator("#fullscreen").click()
            page.wait_for_function(
                "document.getElementById('fullscreen').getAttribute('aria-pressed') === 'false'"
            )
            # Unequal capacities, route filtering, cost and exports.
            page.locator("#fleet-plus").click()
            page.locator("#fleet-plus").click()
            assert page.locator("#vehicles").input_value() == "3"
            page.locator("#fleet-minus").click()
            assert page.locator("#vehicles").input_value() == "2"
            page.locator("#fleet-plus").click()
            page.locator("#fleet-options summary").click()
            page.locator("#individual").check()
            for i, value in enumerate([200, 170, 160]):
                page.locator(f"#vehicle-capacity-{i}").fill(str(value))
            page.locator("#run").click()
            solved()
            page.wait_for_function("""() => {
              const marks = [...document.querySelectorAll(".map-pin.stop-pin[data-order]")];
              return new Set(marks.map(m => m.dataset.vehicle)).size >= 2 &&
                marks.length < 25 && document.getElementById("map-wrap").dataset.routeState === "animating";
            }""")
            assert page.evaluate("""() => {
              const byVehicle = {};
              for (const pin of document.querySelectorAll(".map-pin.stop-pin[data-order]"))
                (byVehicle[pin.dataset.vehicle] ||= []).push(Number(pin.dataset.order));
              return Object.values(byVehicle).every(orders => orders.sort((a,b)=>a-b).every((n,i)=>n===i+1));
            }""")
            assert page.evaluate("""() => document.getElementById("map-wrap").getBoundingClientRect().top >= document.querySelector(".topbar").getBoundingClientRect().bottom - 2""")
            shot("02_multi_routes_in_progress.png")
            page.wait_for_function("document.getElementById('map-wrap').dataset.routeState === 'complete'")
            assert page.locator("#replay-routes").is_visible()
            # Route actions are real, sufficiently large buttons in both themes.
            for selector in ("#reset-routes", "#replay-routes"):
                assert page.locator(selector).bounding_box()["height"] >= 36
                assert page.locator(selector).evaluate(
                    "(b) => parseFloat(getComputedStyle(b).fontSize) >= 14 && "
                    "parseFloat(getComputedStyle(b).borderTopWidth) >= 1"
                )
            # An intentional replay is available even with reduced motion selected.
            page.emulate_media(reduced_motion="reduce")
            page.locator("#replay-routes").click()
            page.wait_for_function("document.getElementById('map-wrap').dataset.routeState === 'animating'")
            page.wait_for_function("document.getElementById('map-wrap').dataset.routeState === 'complete'")
            page.emulate_media(reduced_motion="no-preference")
            assert page.locator("#vehicle-cards .vehicle-card").count() >= 2
            page.locator("#vehicle-filter").select_option("Vehicle 1")
            assert "/" in page.locator("#visible-stops").inner_text()
            page.locator("#cost-panel summary").click()
            page.locator("#hour-cost").fill("100")
            assert "EGP" in page.locator("#cost-total").inner_text()
            with page.expect_download() as event:
                page.locator("#download").click()
            data = json.loads(Path(event.value.path()).read_text())
            assert "tier1_model" not in data and "tier2_model" not in data
            def display_duration(seconds):
                minutes = math.floor(seconds / 60 + 0.5)
                return f"{minutes // 60}h {minutes % 60}m" if minutes >= 60 else f"{minutes}m"
            active_schedules = [
                v.get("schedule") or v.get("diagnostic_schedule")
                for v in data["plan"]["vehicle_routes"] if v["used"]
            ]
            total = sum(s["completion_seconds"] for s in active_schedules)
            service = sum(s["service_seconds"] for s in data["stops"] if not s.get("depot"))
            assert page.locator("#metric-total").inner_text() == display_duration(total)
            assert page.locator("#metric-service").inner_text() == display_duration(service)
            assert page.locator("#metric-drive").inner_text() == display_duration(data["plan"]["total_drive_seconds"])
            with page.expect_download() as event:
                page.locator("#download-csv").click()
            assert "estimated_arrival" in Path(event.value.path()).read_text()
            shot("02_unequal_fleet.png")
            # Reset a filtered demo: only computed results disappear.
            selected_route = page.locator("#route").input_value()
            page.locator("#reset-routes").click()
            assert page.locator("#route").input_value() == selected_route
            assert page.locator("#vehicles").input_value() == "3"
            assert page.locator(".unassigned-pin").count() == 25
            assert not page.locator("#kpis").is_visible()
            assert not page.locator("#replay-routes").is_visible()
            assert not page.locator("#reset-routes").is_visible()
            assert page.locator("#map-wrap").get_attribute("data-route-state") == "preview"
            page.locator("#run").click()
            solved()
            page.wait_for_function("document.getElementById('map-wrap').dataset.routeState === 'complete'")
            page.locator("#vehicle-filter").select_option("")
            page.locator("#fleet-options summary").click()
            page.set_viewport_size({"width": 1366, "height": 768})
            page.evaluate("window.scrollTo(0,0)")
            page.wait_for_timeout(350)
            def logo_fits():
                return page.evaluate("""() => {
                    const img = document.getElementById("brand-logo");
                    const a = img.getBoundingClientRect(), b = img.closest(".brand").getBoundingClientRect();
                    return img.complete && img.naturalWidth === 800 && !!getComputedStyle(img).clipPath &&
                      a.top + a.height * 58/450 >= b.top - 1 &&
                      a.top + a.height * 334/450 <= b.bottom + 1 &&
                      getComputedStyle(document.querySelector(".topbar")).borderBottomColor !== "rgba(0, 0, 0, 0)";
                }""")
            assert logo_fits()
            if screenshot_dir:
                page.screenshot(path=str(Path(screenshot_dir) / "02_laptop_dark.png"))
            dark_box = page.locator("#map-wrap").bounding_box()
            page.locator("#theme").click()
            page.wait_for_timeout(400)
            assert logo_fits()
            light_box = page.locator("#map-wrap").bounding_box()
            assert abs(dark_box["width"] - light_box["width"]) < 2, (dark_box, light_box)
            assert abs(dark_box["height"] - light_box["height"]) < 2, (dark_box, light_box)
            if screenshot_dir:
                page.screenshot(path=str(Path(screenshot_dir) / "02_laptop_light.png"))
            # The floating summary must not obscure attribution.
            dock = page.locator("#kpis").bounding_box()
            attribution = page.locator(".leaflet-control-attribution").bounding_box()
            assert dock["y"] >= attribution["y"] + attribution["height"], (dock, attribution)
            page.locator("#fullscreen").click()
            page.wait_for_function("document.getElementById('fullscreen').getAttribute('aria-pressed') === 'true'")
            assert page.locator("#map").bounding_box()["width"] > 1300
            page.locator("#fullscreen").click()
            page.wait_for_function("document.getElementById('fullscreen').getAttribute('aria-pressed') === 'false'")
            page.locator("#theme").click()
            page.set_viewport_size({"width": 1440, "height": 1250})
            # Manual creation: coverage stays visible on the freely pannable
            # world street map, and switching Offline preserves private edits.
            page.locator('[data-source="manual"]').click()
            page.wait_for_selector(".routing-coverage")
            assert page.locator("#coverage-key").is_visible()
            page.locator("#street-map").click()
            page.wait_for_function("document.getElementById('map-status').textContent.includes('Street basemap')")
            for _ in range(10):
                page.locator(".leaflet-control-zoom-out").click()
                page.wait_for_timeout(350)
            page.wait_for_timeout(600)
            distant = page.evaluate("DispatchMap.projectPoint(31.2, 29.9)")
            box = page.locator("#map").bounding_box()
            assert 0 < distant["x"] < box["width"] and 0 < distant["y"] < box["height"]
            page.locator("#fit").click()
            page.locator("#offline-map").click()
            page.wait_for_timeout(500)
            before = len(tiles)
            # Click known road-node coordinates using the mapping adapter's
            # geographic projection. Arbitrary center pixels can land outside
            # the service boundary depending on viewport and layout.
            with urlopen(address + "/api/v2/template", timeout=10) as template:
                depot = (
                    float(template.headers["X-Depot-Lat"]),
                    float(template.headers["X-Depot-Lng"]),
                )
                candidates = [
                    (float(row["lat"]), float(row["lng"]))
                    for row in csv.DictReader(io.StringIO(template.read().decode()))
                ]

            def projection(point):
                return page.evaluate(
                    "([lat,lng])=>DispatchMap.projectPoint(lat,lng)", list(point)
                )

            points = [depot]
            while len(points) < 4:
                projected = [projection(p) for p in points]
                possible = [p for p in candidates if p not in points]
                candidate = max(
                    possible,
                    key=lambda p: min(
                        math.hypot(
                            projection(p)["x"] - x["x"], projection(p)["y"] - x["y"]
                        )
                        for x in projected
                    ),
                )
                points.append(candidate)
            for point in points:
                pixel = projection(point)
                page.locator("#map").click(position=pixel)
                page.wait_for_timeout(150)
            assert page.locator("#draft-table tr").count() == 3
            page.locator('#draft-table input[aria-label="M001 packages"]').fill("2")
            page.locator('#draft-table input[aria-label="M001 volume"]').fill("16")
            page.locator('#draft-table input[aria-label="M001 start"]').fill("09:30")
            page.locator('#draft-table input[aria-label="M001 end"]').fill("11:00")
            page.locator("#manual-time").fill("10:00")
            page.locator("#vehicles").fill("1")
            shot("03_manual_draft.png")
            page.locator("#run").click()
            solved()
            assert (
                len(tiles) == before
                and page.locator("#map-wrap").get_attribute("data-mode") == "offline"
            )
            assert page.locator("#stops-table tr").count() == 3
            shot("04_manual_dispatch.png")
            page.locator("#reset-routes").click()
            assert page.locator("#draft-table tr").count() == 3
            assert page.locator('#draft-table input[aria-label="M001 packages"]').input_value() == "2"
            assert page.locator(".unassigned-pin").count() == 3
            assert not page.locator("#kpis").is_visible()
            assert page.locator("#coverage-key").is_visible()
            page.locator("#run").click()
            solved()
            page.wait_for_function("document.getElementById('map-wrap').dataset.routeState === 'complete'")
            page.locator("#save-current").click()
            page.locator("#save-name").fill("QA private dispatch")
            page.locator('#save-form button[type="submit"]').click()
            assert page.locator("#saved-results .saved-card").count() == 1
            page.reload(wait_until="domcontentloaded")
            # PWA restores the latest optimized plan rather than opening an
            # empty preview. Deliberately saved plans are still independent.
            page.wait_for_function(
                "document.getElementById('map-wrap').dataset.routeState === 'complete'"
            )
            assert page.locator("#stops-table tr").count() == 3
            page.locator("#saved-link").click()
            assert page.locator("#saved-results .saved-card").count() == 1
            before = len(tiles)
            page.locator("#saved-results button", has_text="Open plan").click()
            assert "Saved dispatch restored" in page.locator("#notice").inner_text()
            assert (
                len(tiles) == before
                and page.locator("#map-wrap").get_attribute("data-mode") == "offline"
            )
            assert page.locator("#stops-table tr").count() == 3
            shot("04b_saved_dispatch.png")
            page.locator("#reset-routes").click()
            assert page.locator(".unassigned-pin").count() == 3
            assert page.locator("#run").is_disabled()
            assert "Upload the original CSV" in page.locator("#notice").inner_text()
            page.locator("#saved-link").click()
            page.on("dialog", lambda dialog: dialog.accept())
            page.locator("#saved-results button", has_text="Delete").click()
            assert page.locator("#saved-results .saved-card").count() == 0
            page.locator('nav button[data-page="planner"]').click()
            # CSV sample input is also local and contains no reference truth.
            page.locator('[data-source="custom"]').click()
            page.wait_for_selector(".routing-coverage")
            assert page.locator("#coverage-key").is_visible()
            page.locator("#sample").click()
            page.wait_for_function(
                "document.getElementById('csv-info').textContent.includes('Synthetic sample loaded')"
            )
            page.wait_for_function(
                "document.getElementById('map-wrap').dataset.routeState === 'preview'"
            )
            assert page.locator(".unassigned-pin").count() >= 2
            before = len(tiles)
            page.locator("#run").click()
            solved()
            assert len(tiles) == before
            page.locator("#reset-routes").click()
            assert page.locator(".unassigned-pin").count() >= 2
            assert "Synthetic sample loaded" in page.locator("#csv-info").inner_text()
            assert not page.locator("#run").is_disabled()
            assert page.locator("#coverage-key").is_visible()
            page.locator("#run").click()
            solved()
            page.wait_for_function("document.getElementById('map-wrap').dataset.routeState === 'complete'")
            page.locator("#theme").click()
            assert page.locator("#brand-logo").get_attribute("src") == "/brand/logo-light.png"
            shot("05_light.png")
            page.locator("#theme").click()
            assert page.locator("#brand-logo").get_attribute("src") == "/brand/logo-dark.png"
            shot("05_dark.png")
            page.set_viewport_size({"width": 390, "height": 844})
            page.wait_for_timeout(300)
            assert page.evaluate("document.documentElement.scrollWidth-innerWidth") == 0
            assert logo_fits()
            shot("06_mobile.png")
            # Actual research page is separately served, not a hidden product tab.
            page.goto(address + "/research")
            page.wait_for_selector("#model-results table")
            assert page.locator("#model-results table").count() == 3
            assert page.locator("#map").count() == 0
            page.locator("button[data-page=dataset]").click()
            page.wait_for_selector("#data-results .panel")
            assert not issues, issues
            browser.close()
            print(
                "PASS: pre-optimization points, animated routes, fullscreen, named offline map, online-layer switch (mocked), product/research separation, unequal fleet, manual map editing, saved plans, CSV, ETA, costs, exports, dark/mobile."
            )
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()
        log.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--chromium-path")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--screenshot-dir")
    a = p.parse_args()
    check(a.chromium_path, a.port, a.screenshot_dir)
