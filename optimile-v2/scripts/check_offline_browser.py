"""Optional mobile PWA acceptance: real backend, service worker, offline reload
and ordered recovery of completed stops. Requires Playwright and the V2 bundle.
All map tile requests and live provider calls are disabled.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]


def check(chromium_path=None, port=8779, screenshot_dir=None):
    from playwright.sync_api import sync_playwright

    address = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryDirectory() as private_volume, tempfile.TemporaryFile() as log:
        env = {**os.environ, "OPTIMILE_TOMTOM_KEY": "",
               "OPTIMILE_PUBLIC_DEMO": "1", "OPTIMILE_PUBLIC_LIVE_TRAFFIC": "0",
               "OPTIMILE_TRAFFIC_BUDGET_PATH": str(Path(private_volume) / "budget.json")}

        def start_server():
            process = subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "src.serving.v2_api:app",
                 "--host", "127.0.0.1", "--port", str(port)],
                cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
            for _ in range(120):
                try:
                    with urlopen(address + "/ready", timeout=1) as response:
                        if response.status == 200:
                            return process
                except OSError:
                    time.sleep(.25)
            process.terminate()
            process.wait()
            raise RuntimeError("The local server or V2 data bundle is not ready.")

        def get(path):
            with urlopen(address + path, timeout=90) as result:
                assert result.headers["Cache-Control"] == "no-store"
                return json.load(result)

        def post(path, data):
            with urlopen(Request(address + path, data=json.dumps(data).encode(),
                         headers={"Content-Type": "application/json"}), timeout=90) as result:
                assert result.headers["Cache-Control"] == "no-store"
                return json.load(result)

        server = start_server()
        try:
            with sync_playwright() as playwright:
                options = {"headless": True}
                if chromium_path:
                    options.update(executable_path=chromium_path,
                        args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"])
                browser = playwright.chromium.launch(**options)
                context = browser.new_context(viewport={"width": 375, "height": 812},
                    is_mobile=True, has_touch=True, reduced_motion="reduce")
                page = context.new_page()
                issues = []
                page.on("pageerror", lambda e: issues.append(str(e)))
                page.route("https://tile.openstreetmap.org/**", lambda r: r.abort())
                # Emulate the no-native-prompt case (e.g. iOS Safari).
                page.add_init_script("window.addEventListener('beforeinstallprompt', e=>{e.preventDefault();e.stopImmediatePropagation();}, true)")
                page.goto(address, wait_until="domcontentloaded")
                page.wait_for_function("OfflineDispatch.ready && !!navigator.serviceWorker.controller", timeout=90000)
                assert page.evaluate("async()=>Boolean(await caches.match('/') && await caches.match('/api/v2/basemap'))")
                assert page.locator("#saved-count").is_visible()
                assert page.locator("#install-app").is_visible()
                page.locator("#install-app").click()
                assert "Add to Home Screen" in page.locator("#install-dialog").inner_text()
                page.locator("#install-close").click()
                assert page.locator("#install-app").is_visible()
                page.wait_for_function("!document.querySelector('#run').disabled")
                page.locator("#route").select_option("EGSIM_00137")
                page.locator("#vehicles").fill("2")
                page.wait_for_function("!document.querySelector('#run').disabled")
                page.locator("#run").click()
                page.wait_for_function("!!OfflineDispatch.get()?.plan && !document.querySelector('#dynamic-start').disabled", timeout=120000)
                # Optimized plan also survives offline reload before dispatch.
                context.set_offline(True)
                page.reload(wait_until="domcontentloaded")
                page.wait_for_function("!!OfflineDispatch.get()?.plan && !document.querySelector('#kpis').hidden", timeout=60000)
                assert page.locator("#run").is_disabled()
                assert page.locator("#dynamic-start").is_disabled()
                assert page.locator("#map-wrap").get_attribute("data-mode") == "offline"
                context.set_offline(False)
                page.wait_for_function("!document.querySelector('#dynamic-start').disabled", timeout=60000)
                page.locator("#dynamic-start").click()
                page.wait_for_function("!!OfflineDispatch.get()?.active && !document.querySelector('#dynamic-complete').disabled", timeout=120000)
                initial = page.evaluate("OfflineDispatch.get().active")
                assert initial["checkpoint_persistent"] and initial["checkpoint"]
                assert initial["metrics"]["pending"] == 25
                sid = initial["session_id"]
                endpoint = "/api/v2/dynamic/" + sid
                context.set_offline(True)
                page.wait_for_function("document.querySelector('#offline-status').dataset.connection==='offline'")
                assert page.locator("#street-map").is_disabled()
                assert page.locator("#dynamic-orders").evaluate("e=>e.inert")
                assert page.locator("#dynamic-traffic").evaluate("e=>e.inert")
                for count, vehicle in enumerate(("Vehicle 1", "Vehicle 2"), 1):
                    page.locator("#dynamic-vehicle").select_option(vehicle)
                    page.locator("#dynamic-complete").click()
                    page.wait_for_function("n=>OfflineDispatch.get().queue.length===n", arg=count)
                local = page.evaluate("OfflineDispatch.projected()")
                assert local["metrics"]["pending"] == 23
                assert [r["order"] for r in local["history"]] == [1, 1]
                page.locator("#language").click()
                page.wait_for_function("document.documentElement.dir==='rtl'")
                assert page.locator("#language").inner_text() == "English"
                assert page.locator("#saved-count").is_visible()
                page.reload(wait_until="domcontentloaded")
                page.wait_for_function("!document.querySelector('#dynamic-controls').hidden", timeout=60000)
                assert page.locator("html").get_attribute("lang") == "ar"
                assert page.evaluate("OfflineDispatch.get().queue.length") == 2
                assert page.evaluate("OfflineDispatch.projected().completed") == local["completed"]
                page.locator("#dynamic-vehicle").select_option("Vehicle 1")
                page.locator("#dynamic-complete").click()
                page.wait_for_function("OfflineDispatch.get().queue.length===3")
                local = page.evaluate("OfflineDispatch.projected()")
                assert local["history"][-1]["order"] == 2
                if screenshot_dir:
                    folder = Path(screenshot_dir)
                    folder.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(folder / "offline-arabic.png"))
                # A real process restart: neither the server session nor its
                # cached routes survive, only the private signing key does.
                server.terminate()
                server.wait(timeout=20)
                server = start_server()
                try:
                    get(endpoint)
                except HTTPError as error:
                    assert error.code == 404
                else:
                    raise AssertionError("Dispatch unexpectedly survived in server memory.")
                context.set_offline(False)
                page.wait_for_function("OfflineDispatch.get().queue.length===0", timeout=90000)
                synced = get(endpoint)
                for field in ("completed", "revision", "routes", "map", "history"):
                    assert synced[field] == local[field], field
                assert synced["metrics"]["pending"] == 22
                # Simulate 'server applied event, response lost': keep the
                # browser offline queue, apply the identical event externally,
                # then reconnect. No later stop may be completed accidentally.
                context.set_offline(True)
                page.locator("#dynamic-vehicle").select_option("Vehicle 1")
                page.locator("#dynamic-complete").click()
                page.wait_for_function("OfflineDispatch.get().queue.length===1")
                queued = page.evaluate("OfflineDispatch.get().queue[0]")
                applied = post(endpoint + "/event", {"kind": "complete", "vehicle": queued["vehicle"],
                    "stop_id": queued["stop_id"], "revision": synced["revision"]})
                context.set_offline(False)
                page.wait_for_function("OfflineDispatch.get().queue.length===0", timeout=90000)
                current = get(endpoint)
                assert current["revision"] == applied["revision"] == synced["revision"] + 1
                assert current["completed"] == applied["completed"]
                assert page.evaluate("async path=>!(await caches.match(path))", address + endpoint)
                page.locator("#language").click()
                assert page.locator("html").get_attribute("dir") == "ltr"
                assert page.locator("#language").inner_text() == "العربية"
                assert page.locator("#page-title").inner_text() == "Manage dispatch"
                page.wait_for_timeout(300)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                assert not issues, issues
                browser.close()
                print("PASS: Arabic/English, real offline PWA reload, checkpoint restart recovery, exact order and lost-response idempotence.")
        finally:
            server.terminate()
            server.wait(timeout=20)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--chromium-path")
    parser.add_argument("--port", type=int, default=8779)
    parser.add_argument("--screenshot-dir")
    args = parser.parse_args()
    check(args.chromium_path, args.port, args.screenshot_dir)
