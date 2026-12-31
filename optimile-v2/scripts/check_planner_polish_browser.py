"""Optional real-browser regression for hard-window KPI and planner controls.
Uses the local fictional V2 bundle; no external map tile or traffic calls.
"""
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


def check(chromium_path=None, port=8781, screenshot_dir=None):
    from playwright.sync_api import sync_playwright

    address = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryFile() as log:
        server = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "src.serving.v2_api:app",
             "--host", "127.0.0.1", "--port", str(port)], cwd=ROOT,
            env={**os.environ, "OPTIMILE_TOMTOM_KEY": ""},
            stdout=log, stderr=subprocess.STDOUT)
        try:
            for _ in range(120):
                try:
                    with urlopen(address + "/ready", timeout=1) as response:
                        if response.status == 200:
                            break
                except OSError:
                    time.sleep(.25)
            else:
                raise RuntimeError("Local V2 bundle/server not ready.")
            with sync_playwright() as p:
                options = {"headless": True}
                if chromium_path:
                    options.update(executable_path=chromium_path,
                        args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"])
                browser = p.chromium.launch(**options)
                page = browser.new_page(viewport={"width": 1366, "height": 768},
                                        reduced_motion="reduce")
                issues = []
                page.on("pageerror", lambda error: issues.append(str(error)))
                page.route("https://tile.openstreetmap.org/**", lambda route: route.abort())
                page.goto(address, wait_until="domcontentloaded")
                page.wait_for_function("OfflineDispatch.ready && !document.querySelector('#run').disabled", timeout=90000)
                page.locator("#route").select_option("EGSIM_00137")
                page.wait_for_function("!document.querySelector('#run').disabled")
                box = page.locator("#windows")
                assert box.is_visible() and not box.is_checked()
                assert page.locator("#windows-hint").inner_text() == "Off: arrival estimates only."
                box.check()
                assert page.locator("#windows-hint").inner_text() == "On: start service in window; wait if early."
                with page.expect_response(lambda r: r.url.endswith("/api/v2/plan") and
                                          r.request.method == "POST", timeout=120000) as received:
                    page.locator("#run").click()
                result = received.value
                assert result.ok, result.status
                data = result.json()
                plan, schedule = data["plan"], data["plan"]["schedule"]
                assert data["status"] == "feasible" and schedule["window_feasible"] is True
                assert plan["drive_seconds"] == schedule["drive_seconds"] > 0
                assert plan["enforce_windows"] is True
                page.wait_for_function("document.querySelector('#map-wrap').dataset.routeState==='complete'", timeout=90000)
                expected = page.evaluate("seconds=>duration(seconds)", schedule["drive_seconds"])
                assert page.locator("#metric-drive").inner_text() == expected
                assert page.locator("#metric-total").inner_text() == page.evaluate("seconds=>duration(seconds)", schedule["completion_seconds"])
                # Legacy saved plans may only expose driving time inside the
                # schedule. Their KPI and saved card must still be readable.
                page.evaluate("""data=>{delete data.plan.drive_seconds; renderPlan(data,false,true,false);}""", data)
                assert page.locator("#metric-drive").inner_text() == expected
                for label in ("Fictional QA one", "Fictional QA two"):
                    page.locator("#save-current").click()
                    page.locator("#save-name").fill(label)
                    page.locator('#save-form button[type="submit"]').click()
                assert page.locator("#saved-count").inner_text() == "2"
                assert page.locator("#saved-results .saved-card").count() == 2
                assert expected in page.locator("#saved-results .saved-card").first.inner_text()
                assert page.locator("#saved-count").evaluate("""e=>getComputedStyle(e,'::before').content==='"("' &&
                    getComputedStyle(e,'::after').content==='")"' && getComputedStyle(e).borderTopWidth==='0px'""")
                assert page.locator("#dynamic-start").inner_text() == "Start dispatch"
                assert page.locator("#manifest-link").inner_text() == "Delivery schedule"
                # Sticky navigation must win hit-testing if scrolling places
                # the map controls directly behind it.
                page.evaluate("""()=>{window.scrollTo(0,0);const r=document.querySelector('#fit').getBoundingClientRect();
                    const h=document.querySelector('.topbar').getBoundingClientRect();
                    window.scrollBy(0,r.top+r.height/2-h.bottom/2);}""")
                page.wait_for_timeout(200)
                assert page.evaluate("""()=>{const r=document.querySelector('#fit').getBoundingClientRect();
                    const x=r.left+r.width/2,y=r.top+r.height/2;
                    return y>0 && y<document.querySelector('.topbar').getBoundingClientRect().bottom &&
                    Boolean(document.elementFromPoint(x,y)?.closest('.topbar'));}"""), "Map control covered sticky header"
                page.evaluate("window.scrollTo(0,0)")
                page.locator("#fullscreen").click()
                page.wait_for_function("!!document.fullscreenElement || document.querySelector('.map-panel').classList.contains('expanded-map')")
                assert page.evaluate("""()=>{const r=document.querySelector('#fit').getBoundingClientRect();
                    return Boolean(document.elementFromPoint(r.left+r.width/2,r.top+r.height/2)?.closest('#fit'));}""")
                page.locator("#fullscreen").click()
                page.wait_for_function("!document.fullscreenElement && !document.querySelector('.map-panel').classList.contains('expanded-map')")
                page.locator("#manifest-link").click()
                page.wait_for_timeout(200)
                assert page.locator("#manifest-panel").is_visible()

                for width,height in ((1366,768),(375,812)):
                    page.set_viewport_size({"width":width,"height":height})
                    for language in ("en","ar"):
                        if page.locator("html").get_attribute("lang") != language:
                            page.locator("#language").click()
                        for theme in ("dark","light"):
                            if page.locator("html").get_attribute("data-theme") != theme:
                                page.locator("#theme").click()
                            page.evaluate("window.scrollTo(0,0)")
                            page.wait_for_timeout(150)
                            assert page.locator("#windows").is_checked()
                            hint=page.locator("#windows-hint").inner_text()
                            assert ("wait if early" in hint if language=="en" else "الانتظار مسموح" in hint)
                            assert page.locator(".delivery-window-option").evaluate("""e=>getComputedStyle(e).backgroundColor==
                                getComputedStyle(document.querySelector('.configuration')).backgroundColor""")
                            assert page.locator("#saved-count").is_visible()
                            assert page.evaluate("""()=>{const f=document.querySelector('.map-footer').getBoundingClientRect();
                                const a=document.querySelector('#reset-routes').getBoundingClientRect();
                                const b=document.querySelector('#replay-routes').getBoundingClientRect();
                                const start=document.querySelector('#dynamic-start').getBoundingClientRect();
                                const schedule=document.querySelector('#manifest-link').getBoundingClientRect();
                                const h=document.querySelector('.topbar-inner'), n=document.querySelector('.top-nav');
                                return document.documentElement.scrollWidth<=innerWidth && h.scrollWidth<=h.clientWidth
                                  && n.scrollWidth<=n.clientWidth && f.bottom-a.bottom>=8 && f.bottom-b.bottom>=8
                                  && Math.abs(a.height-b.height)<1 && Math.abs(start.height-schedule.height)<1;}"""), (width,language,theme)
                            if screenshot_dir:
                                folder=Path(screenshot_dir)
                                folder.mkdir(parents=True,exist_ok=True)
                                page.screenshot(path=str(folder/f"planner-{width}-{language}-{theme}.png"))
                # Actual offline reload with the hard-window setting preserved
                # and the original single-vehicle drive KPI still present.
                page.locator("#language").click()  # back to English
                page.context.set_offline(True)
                page.reload(wait_until="domcontentloaded")
                page.wait_for_function("!!OfflineDispatch.get()?.plan && !document.querySelector('#kpis').hidden",timeout=60000)
                assert page.locator("#metric-drive").inner_text()==expected
                assert page.locator("#windows").is_checked()
                page.context.set_offline(False)
                page.wait_for_function("!document.querySelector('#dynamic-start').disabled")
                page.locator("#dynamic-start").click()
                page.wait_for_function("!!OfflineDispatch.get()?.active && !document.querySelector('#dynamic-complete').disabled",timeout=120000)
                active=page.evaluate("OfflineDispatch.get().active")
                assert active["enforce_windows"] is True
                page.context.set_offline(True)
                page.locator("#dynamic-complete").click()
                page.wait_for_function("OfflineDispatch.get().queue.length===1")
                page.context.set_offline(False)
                page.wait_for_function("OfflineDispatch.get().queue.length===0",timeout=90000)
                assert page.evaluate("OfflineDispatch.get().active.completed.length") == 1
                assert not issues, issues
                print("PASS: single-vehicle hard-window drive KPI, legacy saved plan, desktop/mobile EN/AR dark/light, map sticky/fullscreen, compact actions, offline reload/sync.")
                browser.close()
        finally:
            server.terminate()
            server.wait(timeout=20)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--chromium-path")
    parser.add_argument("--port",type=int,default=8781)
    parser.add_argument("--screenshot-dir")
    args = parser.parse_args()
    check(args.chromium_path,args.port,args.screenshot_dir)
