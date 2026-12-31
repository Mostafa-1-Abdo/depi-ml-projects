"""Exercise the actual V2 product with local artifacts, no paid/external API calls."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]


def check(chromium_path=None, port=8772, screenshot_dir=None):
    from playwright.sync_api import sync_playwright

    address = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryFile() as log:
        server = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "src.serving.v2_api:app",
             "--host", "127.0.0.1", "--port", str(port)],
            cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
            env={**os.environ, "OPTIMILE_TOMTOM_KEY": ""},
        )
        try:
            for _ in range(100):
                try:
                    urlopen(address + "/health", timeout=1).close()
                    break
                except OSError:
                    time.sleep(0.25)
            else:
                raise RuntimeError("Local server did not start.")
            with sync_playwright() as p:
                options = {"headless": True}
                if chromium_path:
                    options.update(executable_path=chromium_path,
                                   args=["--no-sandbox", "--no-zygote", "--disable-dev-shm-usage"])
                browser = p.chromium.launch(**options)
                page = browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce")
                issues = []
                page.on("pageerror", lambda e: issues.append(str(e)))
                page.route("https://tile.openstreetmap.org/**", lambda r: r.abort())

                def state():
                    return page.locator("#map-wrap").get_attribute("data-route-state")

                def wait_state(name):
                    page.wait_for_function("(value) => document.getElementById('map-wrap').dataset.routeState===value", arg=name, timeout=90000)

                def click_update(selector, suffix, notice):
                    with page.expect_response(lambda r: r.url.endswith(suffix) and r.request.method == "POST", timeout=90000) as event:
                        page.locator(selector).click()
                    res = event.value
                    assert res.ok, res.text()
                    data = res.json()
                    page.wait_for_function("(value)=>document.getElementById('dynamic-event-log').textContent.includes(value)", arg=notice, timeout=90000)
                    assert state() == "dynamic"
                    return data

                def shot(name):
                    if screenshot_dir:
                        root = Path(screenshot_dir)
                        root.mkdir(exist_ok=True, parents=True)
                        page.evaluate("window.scrollTo(0,0)")
                        page.screenshot(path=str(root / name))

                page.goto(address + "/?traffic_test=1", wait_until="domcontentloaded")
                wait_state("preview")
                page.locator("#fleet-plus").click()
                page.locator("#fleet-plus").click()
                with page.expect_response(lambda r: r.url.endswith("/api/v2/plan") and r.request.method == "POST", timeout=90000) as response:
                    page.locator("#run").click()
                optimized = response.value.json()
                assert optimized["dynamic_seed"]["prepared_id"]
                wait_state("complete")
                data = click_update("#dynamic-start", "/dynamic/start", "Dispatch saved")
                assert page.locator("#dynamic-live").is_disabled()
                assert page.locator("#dynamic-auto").is_disabled()
                assert data["metrics"]["pending"] == 25
                assert [r["sequence"][1:] for r in data["routes"]] == [r["sequence"][1:] for r in optimized["routes"]]
                assert data["map"]["paths"] == optimized["map"]["paths"]
                shot("01_dispatch.png")
                v = next(v for v in data["fleet"] if v["pending"])
                page.locator("#dynamic-vehicle").select_option(v["vehicle"])
                first = v["schedule"][0]["stop_id"]
                data = click_update("#dynamic-complete", "/event", "Offline deliveries synchronized successfully")
                assert first in data["completed"]
                assert data["metrics"]["pending"] == 24
                pos = next(x for x in data["stops"] if x["id"] == first)
                origin = next(x for x in data["stops"] if x.get("vehicle_origin") and x["vehicle"] == v["vehicle"])
                assert (pos["lat"], pos["lng"]) == (origin["lat"], origin["lng"])

                def choose(button, field, empty):
                    page.locator(button).click()
                    assert page.locator("#map").evaluate("(m)=>getComputedStyle(m).cursor") == "crosshair"
                    page.wait_for_timeout(400)
                    pixel = page.evaluate("([lat,lng])=>DispatchMap.projectPoint(lat,lng)", [pos["lat"], pos["lng"]])
                    page.locator("#map").click(position=pixel)
                    page.wait_for_function("([id,empty])=>!document.getElementById(id).textContent.includes(empty)", arg=[field, empty])

                page.locator("#dynamic-orders > summary").click()
                choose("#dynamic-pick-order", "dynamic-order-point", "Selecting location")
                assert "Location selected" in page.locator("#dynamic-order-point").inner_text()
                page.locator("#dynamic-volume").fill("1")
                page.locator("#dynamic-controls .order-options summary").click()
                page.locator("#dynamic-largest").fill("1")
                data = click_update("#dynamic-add", "/event", "New order loaded")
                assert len(data["pending"]) == 25
                assert any(x["stop_id"] == "NEW-001" for x in data["pending"])
                page.locator("#dynamic-cancel-stop").select_option("NEW-001")
                data = click_update("#dynamic-cancel", "/event", "Order cancelled")
                assert "NEW-001" in data["cancelled"] and first in data["completed"]
                before = data["metrics"]["remaining_drive_seconds"]
                page.locator("#dynamic-orders > summary").click()
                page.locator("#dynamic-traffic > summary").click()
                page.locator("#dynamic-test-traffic summary").click()
                choose("#dynamic-pick-traffic", "dynamic-traffic-point", "No area selected")
                page.locator("#dynamic-radius").fill("1000")
                page.locator("#dynamic-slowdown").select_option("3")
                data = click_update("#dynamic-apply-traffic", "/event", "Simulated congestion applied")
                assert data["traffic"]["source"] == "simulated"
                assert data["metrics"]["traffic_delay_seconds"] > 0
                assert data["metrics"]["remaining_drive_seconds"] > before
                shot("02_traffic_dark.png")
                page.locator("#theme").click()
                shot("03_traffic_light.png")
                page.set_viewport_size({"width": 390, "height": 844})
                page.wait_for_timeout(500)
                assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
                page.on("dialog", lambda d: d.accept())
                page.locator("#dynamic-end").click()
                wait_state("complete")
                assert page.locator("#dynamic-start").is_visible() and page.locator("#reset-routes").is_visible()
                assert not issues, issues
                print("PASS dynamic UI: checkpoints, add/cancel, traffic-weighted replanning, mobile, restore original plan.")
                browser.close()
        finally:
            server.terminate()
            server.wait()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--chromium-path")
    p.add_argument("--port", type=int, default=8772)
    p.add_argument("--screenshot-dir")
    a = p.parse_args()
    check(a.chromium_path, a.port, a.screenshot_dir)
