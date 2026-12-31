"""Mocked-provider browser check for live mode. Never uses a real API key."""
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
MOCK_SERVER = """
import sys
from datetime import datetime, timezone
import numpy as np
import uvicorn
from src.serving.v2_api import app, LIVE_TRAFFIC_CACHE
from src.serving import dynamic_api
from src.simulation import traffic
from time import monotonic
offset=[0.]
calls=[0]
LIVE_TRAFFIC_CACHE.clock=lambda:monotonic()+offset[0]
dynamic_api.monotonic=lambda:monotonic()+offset[0]
@app.get("/__test/calls")
def get_calls(): return {"calls":calls[0]}
@app.post("/__test/advance")
def advance(seconds:float): offset[0]+=seconds; return {"offset":offset[0]}
def fake_snapshot(graph):
    calls[0]+=1
    coords=graph['coords']
    starts,ends=coords[graph['rows']],coords[graph['cols']]
    length=np.linalg.norm((ends-starts)*traffic.scale_for(graph),axis=1)
    i=int(np.argmax(length))
    return {'source':'tomtom','sampled_at':datetime.now(timezone.utc).isoformat(),
            'attempted':1,'readings':[{'shape':[starts[i].tolist(),ends[i].tolist()],
                'confidence':0.99,'multiplier':2.,'closed':False}]}
traffic.fetch_tomtom = fake_snapshot
uvicorn.run(app,host='127.0.0.1',port=int(sys.argv[1]))
"""

def check(chromium_path=None, port=8777, screenshot_dir=None):
    from playwright.sync_api import sync_playwright
    address=f"http://127.0.0.1:{port}"
    with tempfile.TemporaryFile() as log:
        server=subprocess.Popen([sys.executable,"-c",MOCK_SERVER,str(port)],cwd=ROOT,
                                stdout=log, stderr=subprocess.STDOUT,
                                env={**os.environ,"OPTIMILE_TOMTOM_KEY":"FAKE-MOCKED-NOT-A-KEY"})
        try:
            for _ in range(100):
                try: urlopen(address+"/health", timeout=1).close(); break
                except OSError: time.sleep(.25)
            else: raise RuntimeError("Local mock server failed to start")
            with sync_playwright() as p:
                options={"headless":True}
                if chromium_path:
                    options.update(executable_path=chromium_path,args=["--no-sandbox","--no-zygote","--disable-dev-shm-usage"])
                browser=p.chromium.launch(**options)
                page=browser.new_page(viewport={"width":1366,"height":768},reduced_motion="reduce")
                issues=[]; events=[]
                page.on("pageerror",lambda e:issues.append(str(e)))
                page.on("request", lambda r: events.append(r.post_data_json) if "/dynamic/" in r.url and r.url.endswith("/event") else None)
                page.route("https://tile.openstreetmap.org/**",lambda r:r.abort())
                page.clock.install()
                page.goto(address)
                page.wait_for_function("document.getElementById('map-wrap').dataset.routeState==='preview'")
                # First Optimize (not Start dispatch) must consume exactly
                # one mocked snapshot and include it in the plan.
                def calls(): return page.request.get(address+"/__test/calls").json()["calls"]
                def advance(seconds):
                    page.request.post(address+"/__test/advance?seconds="+str(seconds))
                    page.clock.fast_forward(seconds*1000)
                with page.expect_response(lambda r:r.url.endswith("/api/v2/plan") and r.request.method=="POST",timeout=90000) as received:
                    page.locator("#run").click()
                plan=received.value.json()
                assert plan["traffic"]["source"]=="tomtom"
                assert plan["traffic"]["matched_edges"]>0 and calls()==1
                page.wait_for_function("document.getElementById('map-wrap').dataset.routeState==='complete'",timeout=90000)
                assert page.locator("#planner-traffic-refresh").is_disabled()
                assert "TomTom snapshot" in page.locator("#map-data-scope").inner_text()
                # Repeated Optimize inside the ten-minute cache window must
                # not contact the provider again.
                with page.expect_response(lambda r:r.url.endswith("/api/v2/plan") and r.request.method=="POST",timeout=90000) as received:
                    page.locator("#run").click()
                assert received.value.ok and calls()==1
                page.wait_for_function("document.getElementById('map-wrap').dataset.routeState==='complete'")
                advance(61)
                page.wait_for_function("!document.getElementById('planner-traffic-refresh').disabled")
                with page.expect_response(lambda r:r.url.endswith("/api/v2/plan") and r.request.method=="POST",timeout=90000) as received:
                    page.locator("#planner-traffic-refresh").click()
                assert received.value.ok and calls()==2
                page.wait_for_function("document.getElementById('notice').textContent.includes('Live travel estimates refreshed')")
                assert page.locator("#planner-traffic-refresh").is_disabled()
                with page.expect_response(lambda r:r.url.endswith("/api/v2/plan") and r.request.method=="POST",timeout=90000) as received:
                    advance(601)
                assert received.value.ok
                optimized=received.value.json()
                assert optimized["dynamic_seed"]["prepared_id"]
                page.wait_for_function("document.getElementById('notice').textContent.includes('Live travel estimates refreshed')",timeout=90000)
                # Wait for the automatic planner request to complete.
                page.wait_for_function("!document.getElementById('dynamic-start').disabled",timeout=90000)
                assert calls()==3
                # Start dispatch reuses planner's cached observation. Live
                # mode is already on, not an extra mandatory step.
                with page.expect_response(lambda r:r.url.endswith("/dynamic/start") and r.request.method=="POST",timeout=90000) as received:
                    page.locator("#dynamic-start").click()
                d=received.value.json()
                assert d["auto_live"] and d["traffic"]["source"]=="tomtom" and calls()==3
                assert [r["sequence"][1:] for r in d["routes"]] == [r["sequence"][1:] for r in optimized["routes"]]
                assert d["map"]["paths"] == optimized["map"]["paths"]
                page.wait_for_function("document.getElementById('map-wrap').dataset.routeState==='dynamic'",timeout=90000)
                page.locator("#dynamic-traffic > summary").click()
                assert not page.locator("#dynamic-test-traffic").is_visible()
                assert page.locator("#dynamic-auto").is_checked()
                assert page.locator("#dynamic-live").is_disabled()
                assert "Last update" in page.locator("#dynamic-live-info").inner_text()
                if screenshot_dir:
                    folder=Path(screenshot_dir);folder.mkdir(parents=True,exist_ok=True)
                    page.evaluate("window.scrollTo(0,0)")
                    page.screenshot(path=str(folder/"live-dark.png"))
                    page.locator("#theme").click();page.screenshot(path=str(folder/"live-light.png"))
                advance(601)
                page.wait_for_function("document.getElementById('dynamic-event-log').textContent.includes('Automatic traffic update received')",timeout=90000)
                assert calls()==4
                assert page.locator("#dynamic-live").is_disabled()
                with page.expect_response(lambda r:r.url.endswith("/event") and r.request.method=="POST",timeout=90000) as received:
                    page.locator("#dynamic-auto").uncheck()
                d=received.value.json()
                assert d["traffic"]["source"]=="static" and not d["auto_live"]
                page.wait_for_function("document.getElementById('dynamic-live').hidden")
                before=calls()
                advance(605)
                page.wait_for_timeout(100)
                assert calls()==before
                assert not issues,issues
                print("PASS: first Optimize live, shared cache, countdown, cached Start dispatch, automatic refresh, switch off.")
                browser.close()
        finally:
            server.terminate();server.wait()

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--chromium-path");p.add_argument("--port",type=int,default=8777);p.add_argument("--screenshot-dir")
    a=p.parse_args();check(a.chromium_path,a.port,a.screenshot_dir)
