"""Regression checks for checkpoint replanning and sparse traffic snapshots."""
import os
import importlib.util
import unittest
from unittest.mock import patch

try:
    import httpx
except ImportError:
    httpx = None
import numpy as np

from src.localization.schema import Depot, Stop, RouteManifest, TravelMatrix
from src.simulation.dynamic import dispatch_seed, start, plan, apply
from src.simulation.traffic import adjusted_graph, scenario, fetch_tomtom, public_samples
from dataclasses import replace


def graph_fixture():
    coords = np.array([[30.05,31.24], [30.05,31.245], [30.05,31.25], [30.053,31.245]])
    edges = [(0,1,50),(1,2,50),(0,3,65),(3,2,65),
             (1,0,50),(2,1,50),(3,0,65),(2,3,65)]
    return {"coords":coords, "rows":np.array([x[0] for x in edges]),
            "cols":np.array([x[1] for x in edges]), "base_seconds":np.array([x[2] for x in edges],float)}


def fixture_manifest():
    return RouteManifest("pilot",Depot("D",30.05,31.24,"Cairo"),
                         (Stop("a",30.05,31.25,1,1000,1000,"z",False),
                          Stop("b",30.053,31.245,1,1000,1000,"z",False)),
                         "fixture","synthetic",departure_date="2025-01-01",departure_time="08:00")


class TrafficTests(unittest.TestCase):
    def test_simulated_graph_uses_a_detour_without_mutation(self):
        from src.simulation.map_paths import road_matrix_for_manifest, route_lines
        g=graph_fixture();m=fixture_manifest()
        updated,summary=adjusted_graph(g,scenario(30.05,31.245,100,4))
        self.assertEqual(summary["source"],"simulated")
        self.assertGreater(summary["affected_edges"],0)
        self.assertEqual(road_matrix_for_manifest(g,m).values[0,1],100)
        self.assertEqual(road_matrix_for_manifest(updated,m).values[0,1],130)
        path=route_lines(updated,m,[("Vehicle 1",[m.depot.node_id,"a"],"#000000")])["paths"][0]["path"]
        self.assertIn([31.245,30.053],path)
        self.assertEqual(g["base_seconds"][0],50)

    @unittest.skipUnless(httpx is not None, 'optional V2 HTTP client')
    def test_live_probe_uses_public_coordinates_and_directed_geometry(self):
        g=graph_fixture()
        payload={"flowSegmentData":{"currentSpeed":20,"freeFlowSpeed":40,"confidence":0.9,
                 "roadClosure":False,"coordinates":{"coordinate":[
                    {"latitude":30.05,"longitude":31.24},{"latitude":30.05,"longitude":31.245}]}}}
        requests=[]
        def handler(req):
            requests.append(req)
            return httpx.Response(200,json=payload)
        with patch.dict(os.environ,{"OPTIMILE_TOMTOM_KEY":"mock-key"}):
            with httpx.Client(transport=httpx.MockTransport(handler)) as client:
                snapshot=fetch_tomtom(g,client=client)
        self.assertEqual(len(requests),len(public_samples(g)))
        self.assertLessEqual(len(requests),8)
        self.assertNotIn("mock-key",repr(snapshot))
        updated,stats=adjusted_graph(g,snapshot)
        self.assertEqual(stats["source"],"tomtom")
        self.assertEqual(updated["base_seconds"][0],100)
        # The reverse edge was not matched by the directed flow sample.
        self.assertEqual(updated["base_seconds"][4],50)

    @unittest.skipUnless(httpx is not None, 'optional V2 HTTP client')
    def test_no_live_key_and_http_error_are_explicit(self):
        with patch.dict(os.environ,{"OPTIMILE_TOMTOM_KEY":""}):
            with self.assertRaisesRegex(ValueError,"OPTIMILE_TOMTOM_KEY"):
                fetch_tomtom(graph_fixture())
        with patch.dict(os.environ,{"OPTIMILE_TOMTOM_KEY":"never-print"}):
            with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(429))) as client:
                with self.assertRaisesRegex(ValueError,"free usage limit") as result:
                    fetch_tomtom(graph_fixture(),client=client)
                self.assertNotIn("never-print",str(result.exception))


@unittest.skipUnless(importlib.util.find_spec('ortools') is not None, 'optional OR-Tools dependency')
class DynamicTests(unittest.TestCase):
    def setUp(self):
        g=self.graph=graph_fixture()
        m=fixture_manifest()
        self.seed=dispatch_seed(m,[3000],[("Vehicle 1", [m.depot.node_id,"a","b"],"#000")],False)
        self.state=start(self.seed)
        self.artifacts=patch("src.simulation.dynamic._artifact",return_value={})
        self.predict=patch("src.simulation.dynamic.predict_travel_matrix",side_effect=lambda m,base,p:
                           TravelMatrix(m.node_ids,base.values,"model_prediction","fixture"))
        self.service=patch("src.simulation.dynamic.predict_service",side_effect=lambda m,p:
                           replace(m,stops=tuple(replace(s,planned_service_seconds=60) for s in m.stops)))
        for patcher in [self.artifacts,self.predict,self.service]:
            patcher.start();self.addCleanup(patcher.stop)

    def update(self,event):
        self.state,self.result=apply(self.state,self.result,event,self.graph,None)

    def test_checkpoint_add_cancel_and_failure_is_atomic(self):
        self.result=plan(self.state,self.graph,None)
        first=self.result["fleet"][0]["schedule"][0]
        stop=self.state["orders"][first["stop_id"]]["stop"]
        self.update({"kind":"complete","vehicle":"Vehicle 1"})
        self.assertIn(first["stop_id"],self.result["completed"])
        self.assertEqual(len(self.result["pending"]),1)
        self.assertEqual(self.result["pending"][0]["order"],2)
        self.assertEqual(self.result["history"][0]["order"],1)
        self.assertEqual(self.state["fleet"]["Vehicle 1"]["ready_seconds"],first["departure_seconds"])
        self.assertEqual(self.state["fleet"]["Vehicle 1"]["lat"],stop.lat)
        self.assertEqual(self.state["fleet"]["Vehicle 1"]["lng"],stop.lng)
        self.update({"kind":"add","vehicle":"Vehicle 1","stop":{"lat":30.05,"lng":31.25,
                       "packages":1,"volume_cm3":500,"max_pkg_volume_cm3":500}})
        self.update({"kind":"cancel","stop_id":"NEW-001"})
        self.assertIn("NEW-001",self.result["cancelled"])
        self.assertEqual(self.result["fleet"][0]["reserved_cancelled_cm3"],500)
        self.assertEqual(self.result["fleet"][0]["available_cm3"],1500)
        revision=self.state["revision"]
        with self.assertRaisesRegex(ValueError,"cannot carry"):
            apply(self.state,self.result,{"kind":"add","vehicle":"Vehicle 1","stop":{
                "lat":30.05,"lng":31.25,"packages":1,"volume_cm3":3000,"max_pkg_volume_cm3":3000}},self.graph,None)
        self.assertEqual(self.state["revision"],revision)
        self.assertNotIn("NEW-002",self.state["orders"])
        with self.assertRaisesRegex(ValueError,"Only a remaining"):
            apply(self.state,self.result,{"kind":"cancel","stop_id":first["stop_id"]},self.graph,None)

    @unittest.skipUnless(httpx is not None, "optional V2 HTTP client")
    def test_start_reuses_exact_optimized_schedule_and_geometry(self):
        from copy import deepcopy
        from datetime import datetime, timezone
        import json
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from src.serving.dynamic_api import PreparedDispatchStore, register_dynamic_routes
        from src.simulation.dynamic import prepared_initial_result
        from src.simulation.map_paths import road_matrix_for_manifest, route_lines
        from src.routing.schedule import evaluate_schedule
        m=fixture_manifest()
        ordered=[m.depot.node_id,"a","b"]
        planned=replace(m,stops=tuple(replace(s,planned_service_seconds=60) for s in m.stops))
        schedule=evaluate_schedule(planned,road_matrix_for_manifest(self.graph,m),ordered)
        optimized={"status":"feasible","plan":{"sequence":ordered,"schedule":schedule},
                   "routes":[{"vehicle":"Vehicle 1","sequence":ordered,"color":"#000"}],
                   "map":route_lines(self.graph,m,[("Vehicle 1",ordered,"#000")]),
                   "traffic":{"source":"static","affected_edges":0}}
        self.seed["live_enabled"]=False
        payload=prepared_initial_result(self.state,optimized)
        self.assertIsNotNone(payload)
        now=[0.]
        store=PreparedDispatchStore(clock=lambda:now[0],ttl=30)
        token=store.remember(self.seed,{"source":"static"},payload)
        seed=json.loads(json.dumps({**self.seed,"prepared_id":token}))
        app=FastAPI()
        register_dynamic_routes(app,lambda:None,lambda:self.graph,prepared=store)
        with patch.dict(os.environ,{"OPTIMILE_TOMTOM_KEY":""}), patch("src.simulation.dynamic.plan",side_effect=AssertionError("Start must not optimize twice")):
            c=TestClient(app)
            response=c.post("/api/v2/dynamic/start",json={"seed":seed})
            self.assertEqual(response.status_code,200,response.text)
            data=response.json()
            self.assertEqual(data["routes"][0]["sequence"][1:],ordered[1:])
            self.assertEqual(data["map"]["paths"],optimized["map"]["paths"])
            self.assertEqual(data["metrics"]["finish_seconds"],schedule["completion_seconds"])
            complete=c.post("/api/v2/dynamic/"+data["session_id"]+"/event",json={"revision":0,"kind":"complete","vehicle":"Vehicle 1"})
            self.assertEqual(complete.status_code,200,complete.text)
            self.assertEqual(complete.json()["pending"][0]["stop_id"],"b")
            # Cached plan is independent from the active session's progress.
            self.assertEqual(store.restore(seed,{"source":"static"})["metrics"]["pending"],2)
        modified=deepcopy(seed)
        modified["capacities"]=[9000]
        self.assertIsNone(store.restore(modified,{"source":"static"}))
        self.assertIsNone(store.restore(seed,{"source":"tomtom","sampled_at":datetime.now(timezone.utc).isoformat()}))
        now[0]=31.
        self.assertIsNone(store.restore(seed,{"source":"static"}))
        # Expired seed still works through the normal planner rather than
        # trusting input from the browser or requiring a new Optimize click.
        with patch.dict(os.environ,{"OPTIMILE_TOMTOM_KEY":""}), patch("src.simulation.dynamic.plan",wraps=plan) as replan:
            response=TestClient(app).post("/api/v2/dynamic/start",json={"seed":seed})
            self.assertEqual(response.status_code,200,response.text)
            self.assertEqual(replan.call_count,1)

    def test_completion_consumes_road_leg_without_replanning_or_model_calls(self):
        self.result=plan(self.state,self.graph,None)
        original=self.result
        card=original["fleet"][0]
        first,second=card["schedule"]
        path=original["map"]["paths"][0]
        cut=path["stop_path_indices"][0]["path_index"]
        with patch("src.simulation.dynamic.plan",side_effect=AssertionError("Completion must not replan")):
            self.update({"kind":"complete","vehicle":"Vehicle 1"})
        self.assertEqual(self.result["fleet"][0]["schedule"],[second])
        self.assertEqual(self.result["fleet"][0]["finish_seconds"],card["finish_seconds"])
        self.assertAlmostEqual(self.result["metrics"]["remaining_drive_seconds"],second["drive_seconds"])
        self.assertAlmostEqual(self.result["metrics"]["remaining_duration_seconds"],second["departure_seconds"]-first["departure_seconds"])
        self.assertEqual(self.result["map"]["paths"][0]["path"],path["path"][cut:])
        self.assertEqual(self.result["map"]["paths"][0]["stop_path_indices"][0]["path_index"],path["stop_path_indices"][1]["path_index"]-cut)
        self.assertEqual(len(original["pending"]),2)
        with patch("src.simulation.dynamic.plan",side_effect=AssertionError("Completion must not replan")):
            self.update({"kind":"complete","vehicle":"Vehicle 1"})
        self.assertEqual(self.result["metrics"]["pending"],0)
        self.assertEqual(self.result["metrics"]["active_vehicles"],0)
        self.assertEqual(self.result["metrics"]["remaining_duration_seconds"],0)
        self.assertEqual(self.result["map"]["paths"],[])
        self.assertEqual(self.result["routes"],[])

    def test_completion_of_one_vehicle_leaves_other_vehicle_unchanged(self):
        m=fixture_manifest()
        self.state=start(dispatch_seed(m,[2000,2000],[
            ("Vehicle 1",[m.depot.node_id,"a"],"#000"),
            ("Vehicle 2",[m.depot.node_id,"b"],"#fff")],False))
        self.result=plan(self.state,self.graph,None)
        other=self.result["fleet"][1]
        path=next(p for p in self.result["map"]["paths"] if p["vehicle"]=="Vehicle 2")
        with patch("src.simulation.dynamic.plan",side_effect=AssertionError("Completion must not replan")):
            self.update({"kind":"complete","vehicle":"Vehicle 1"})
        self.assertEqual(self.result["fleet"][1],other)
        self.assertEqual(self.result["map"]["paths"],[path])
        self.assertEqual(self.result["metrics"]["remaining_drive_seconds"],other["drive_seconds"])
        self.assertEqual(self.result["metrics"]["active_vehicles"],1)

    def test_live_closures_allow_feasible_open_route_and_keep_numbering(self):
        from datetime import datetime, timezone
        from src.simulation.map_paths import planning_road_costs
        # Stop a becomes a directed sink. Visiting b then a is still possible,
        # despite the unavailable a -> b and a -> depot pairs.
        snapshot = {"source":"tomtom", "sampled_at":datetime.now(timezone.utc).isoformat(),
                    "attempted":2,"readings":[
                        {"shape":[[30.05,31.25],[30.05,31.245]],"confidence":.9,"multiplier":1.,"closed":True},
                        {"shape":[[30.05,31.25],[30.053,31.245]],"confidence":.9,"multiplier":1.,"closed":True}]}
        modified, stats = adjusted_graph(self.graph,snapshot)
        self.assertEqual(stats["closed_edges"],2)
        m=fixture_manifest()
        _, _, blocked=planning_road_costs(self.graph,modified,m)
        self.assertTrue(blocked[1,2]); self.assertFalse(blocked[2,1])
        self.result=plan(self.state,self.graph,None)
        self.state,self.result=apply(self.state,self.result,{"kind":"traffic_live"},self.graph,None,snapshot)
        self.assertEqual(self.result["fleet"][0]["sequence"][1:],["b","a"])
        self.assertEqual([r["order"] for r in self.result["pending"]],[1,2])
        self.update({"kind":"complete","vehicle":"Vehicle 1"})
        self.assertEqual(self.result["pending"][0]["order"],2)
        self.assertEqual(self.result["completed"],["b"])
        self.update({"kind":"complete","vehicle":"Vehicle 1"})
        self.assertEqual(self.result["metrics"]["pending"],0)
        self.assertEqual({r["stop_id"]:r["order"] for r in self.result["history"]},{"b":1,"a":2})

    def test_live_closure_inaccessible_delivery_rejects_update_atomically(self):
        from datetime import datetime, timezone
        snapshot = {"source":"tomtom", "sampled_at":datetime.now(timezone.utc).isoformat(),
                    "attempted":2,"readings":[
                        {"shape":[[30.05,31.245],[30.05,31.25]],"confidence":.9,"multiplier":1.,"closed":True},
                        {"shape":[[30.053,31.245],[30.05,31.25]],"confidence":.9,"multiplier":1.,"closed":True}]}
        self.result=plan(self.state,self.graph,None)
        with self.assertRaisesRegex(ValueError,"No accessible road to delivery stop.*a"):
            apply(self.state,self.result,{"kind":"traffic_live"},self.graph,None,snapshot)
        self.assertEqual(self.state["revision"],0)
        self.assertEqual(self.state["traffic"]["source"],"static")
        self.assertEqual(len(self.result["pending"]),2)

    def test_traffic_updates_predicted_time_and_remains_reversible(self):
        self.state["orders"]["b"]["status"]="cancelled"
        self.result=plan(self.state,self.graph,None)
        baseline=self.result["metrics"]["remaining_drive_seconds"]
        self.update({"kind":"traffic_sim","lat":30.05,"lng":31.245,"radius_m":100,"multiplier":4})
        self.assertGreater(self.result["metrics"]["traffic_delay_seconds"],0)
        self.assertGreaterEqual(self.result["metrics"]["remaining_drive_seconds"],baseline)
        self.update({"kind":"traffic_clear"})
        self.assertEqual(self.result["metrics"]["traffic_delay_seconds"],0)
        self.assertEqual(set(x["stop_id"] for x in self.result["pending"]),{"a"})

    @unittest.skipUnless(httpx is not None, 'optional V2 HTTP client')
    def test_automatic_live_tick_is_opt_in_rate_limited_and_stabilizes(self):
        from datetime import datetime, timezone
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from src.serving.dynamic_api import register_dynamic_routes
        app = FastAPI()
        register_dynamic_routes(app, lambda: None, lambda: self.graph)
        snapshot = {"source":"tomtom", "sampled_at":datetime.now(timezone.utc).isoformat(),
                    "attempted":1,"readings":[{"shape":[[30.05,31.24],[30.05,31.245]],
                    "confidence":0.9,"multiplier":1.1,"closed":False}]}
        # Monotonic server clock drives refreshes; HTTP provider is mocked.
        now=[1000.]
        with patch("src.serving.dynamic_api.monotonic", side_effect=lambda:now[0]),              patch("src.serving.dynamic_api.traffic.fetch_tomtom", return_value=snapshot) as fetch,              patch.dict(os.environ,{"OPTIMILE_TOMTOM_KEY":"mock-key"}):
            c=TestClient(app)
            initial=c.post("/api/v2/dynamic/start",json={"seed":self.seed})
            self.assertEqual(initial.status_code,200,initial.text)
            d=initial.json()
            endpoint="/api/v2/dynamic/"+d["session_id"]+"/event"
            def event(kind):
                nonlocal d
                r=c.post(endpoint,json={"revision":d["revision"],"kind":kind})
                self.assertEqual(r.status_code,200,r.text)
                d=r.json()
                return d
            order=d["fleet"][0]["sequence"]
            event("traffic_auto_tick")
            self.assertEqual(fetch.call_count,0)
            event("traffic_auto_on")
            self.assertTrue(d["auto_live"])
            self.assertEqual(fetch.call_count,1)
            self.assertEqual(d["traffic"]["kept_order_vehicles"],1)
            self.assertEqual(d["fleet"][0]["sequence"],order)
            self.assertEqual(d["next_refresh_seconds"],600)
            # Early ticks are local no-ops, even if the browser is too eager.
            rev=d["revision"];now[0]+=599
            event("traffic_auto_tick")
            self.assertEqual(fetch.call_count,1)
            self.assertEqual(d["revision"],rev)
            now[0]+=1
            event("traffic_auto_tick")
            self.assertEqual(fetch.call_count,2)
            self.assertEqual(d["revision"],rev+1)
            event("traffic_auto_off")
            self.assertFalse(d["auto_live"])
            self.assertEqual(d["traffic"]["source"],"static")
            now[0]+=600
            event("traffic_auto_tick")
            self.assertEqual(fetch.call_count,2)


class SharedTrafficCacheTests(unittest.TestCase):
    def test_hosted_budget_refuses_manual_and_survives_restarts(self):
        from datetime import datetime, timezone
        from pathlib import Path
        import json
        import tempfile
        from src.simulation.traffic import LiveTrafficCache, TrafficCooldown
        now=[datetime(2026,12,25,tzinfo=timezone.utc).timestamp()]
        snapshot={"source":"tomtom","sampled_at":datetime.now(timezone.utc).isoformat()}
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{
            "OPTIMILE_TOMTOM_KEY":"fake-secret",
            "OPTIMILE_PUBLIC_DEMO":"1","OPTIMILE_PUBLIC_LIVE_TRAFFIC":"1",
            "OPTIMILE_TRAFFIC_BUDGET_PATH":str(Path(tmp)/"budget.json")
        }), patch("src.simulation.traffic.fetch_tomtom",return_value=snapshot) as fetch:
            def new_cache():
                cache=LiveTrafficCache(clock=lambda:now[0],wall_clock=lambda:now[0])
                cache.cap=16
                return cache
            first=new_cache()
            self.assertTrue(first.available())
            self.assertFalse(first.status()["manual_refresh_allowed"])
            self.assertIs(first.get(graph_fixture())[0],snapshot)
            self.assertEqual(fetch.call_count,1)
            with self.assertRaises(TrafficCooldown):
                first.get(graph_fixture(),force=True)
            second=new_cache()
            self.assertIsNone(second.get(graph_fixture())[0])
            self.assertEqual(second.status()["next_refresh_seconds"],600)
            now[0]+=599
            self.assertIsNone(second.get(graph_fixture())[0])
            self.assertEqual(fetch.call_count,1)
            now[0]+=1
            self.assertIs(second.get(graph_fixture())[0],snapshot)
            self.assertEqual(fetch.call_count,2)
            third=new_cache()
            now[0]+=600
            self.assertIsNone(third.get(graph_fixture())[0])
            self.assertTrue(third.status()["quota_exhausted"])
            self.assertEqual(fetch.call_count,2)
            ledger=Path(tmp)/"budget.json"
            self.assertEqual(set(json.loads(ledger.read_text())),{"month","used","last_attempt"})
            self.assertNotIn("fake-secret",ledger.read_text())
            ledger.write_text("invalid")
            self.assertIsNone(third.get(graph_fixture())[0])
            self.assertEqual(fetch.call_count,2)

    def test_hosted_traffic_requires_explicit_persistent_path(self):
        from src.simulation.traffic import LiveTrafficCache
        with patch.dict(os.environ,{"OPTIMILE_PUBLIC_DEMO":"1","OPTIMILE_PUBLIC_LIVE_TRAFFIC":"1",
                                   "OPTIMILE_TOMTOM_KEY":"fake","OPTIMILE_TRAFFIC_BUDGET_PATH":"/not-a-real-ledger/budget.json"}):
            self.assertFalse(LiveTrafficCache().available())

    def test_cache_reuses_snapshots_and_enforces_manual_cooldown(self):
        from datetime import datetime, timezone
        from src.simulation.traffic import LiveTrafficCache, TrafficCooldown
        now=[10.]
        cache=LiveTrafficCache(clock=lambda:now[0])
        snapshot={"source":"tomtom","sampled_at":datetime.now(timezone.utc).isoformat()}
        with patch.dict(os.environ,{"OPTIMILE_TOMTOM_KEY":"fake"}),              patch("src.simulation.traffic.fetch_tomtom",return_value=snapshot) as fetch:
            self.assertIs(cache.get(graph_fixture())[0],snapshot)
            self.assertEqual(fetch.call_count,1)
            self.assertEqual(cache.status()["manual_refresh_seconds"],60)
            self.assertEqual(cache.status()["next_refresh_seconds"],600)
            for _ in range(5):
                self.assertIs(cache.get(graph_fixture())[0],snapshot)
            self.assertEqual(fetch.call_count,1)
            with self.assertRaises(TrafficCooldown):
                cache.get(graph_fixture(),force=True)
            now[0]+=60
            cache.get(graph_fixture(),force=True)
            self.assertEqual(fetch.call_count,2)
            now[0]+=599
            cache.get(graph_fixture())
            self.assertEqual(fetch.call_count,2)
            now[0]+=1
            cache.get(graph_fixture())
            self.assertEqual(fetch.call_count,3)

    @unittest.skipUnless(importlib.util.find_spec("ortools") is not None,"optional OR-Tools dependency")
    def test_initial_predictor_never_stabilizes_an_inaccessible_prior_sequence(self):
        from src.simulation.predictor import predict_route
        from src.simulation.map_paths import planning_road_costs
        m=fixture_manifest(); g=graph_fixture()
        keep=g["rows"]!=2
        modified={**g,"rows":g["rows"][keep],"cols":g["cols"][keep],"base_seconds":g["base_seconds"][keep]}
        base, extra, blocked=planning_road_costs(g,modified,m)
        with patch("src.simulation.predictor._artifact",return_value={"model_name":"fixture"}), patch("src.simulation.predictor.load_strategy",return_value={"selected_method":"ortools"}), patch("src.simulation.predictor.predict_travel_matrix",side_effect=lambda m,b,p: TravelMatrix(m.node_ids,b.values,"model_prediction","fixture")), patch("src.simulation.predictor.predict_service",side_effect=lambda m,p: replace(m,stops=tuple(replace(s,planned_service_seconds=60) for s in m.stops))):
            result=predict_route(m,base,".",vehicles=[{"vehicle_id":"Vehicle 1","capacity_cm3":4000}],traffic_delta=extra,blocked_arcs=blocked,prior_sequences={"Vehicle 1":[m.depot.node_id,"a","b"]})
        self.assertEqual(result["status"],"feasible")
        self.assertEqual(result["plan"]["vehicle_routes"][0]["sequence"],[m.depot.node_id,"b","a"])

    @unittest.skipUnless(importlib.util.find_spec("ortools") is not None,"optional OR-Tools dependency")
    def test_first_optimize_uses_traffic_delta_before_tier_three(self):
        from src.simulation.predictor import predict_route
        from src.simulation.map_paths import road_matrix_for_manifest
        m=replace(fixture_manifest(),stops=(fixture_manifest().stops[0],))
        g=graph_fixture()
        base=road_matrix_for_manifest(g,m)
        modified,_=adjusted_graph(g,scenario(30.05,31.245,100,4))
        actual=road_matrix_for_manifest(modified,m)
        extra=np.maximum(0,actual.values-base.values)
        with patch("src.simulation.predictor._artifact",return_value={"model_name":"fixture"}),              patch("src.simulation.predictor.load_strategy",return_value={"selected_method":"ortools"}),              patch("src.simulation.predictor.predict_travel_matrix",side_effect=lambda m,b,p:
                   TravelMatrix(m.node_ids,b.values,"model_prediction","fixture")),              patch("src.simulation.predictor.predict_service",side_effect=lambda m,p:
                   replace(m,stops=tuple(replace(s,planned_service_seconds=60) for s in m.stops))):
            fleet=[{"vehicle_id":"Vehicle 1","capacity_cm3":4000}]
            a=predict_route(m,base,".",vehicles=fleet)
            b=predict_route(m,base,".",vehicles=fleet,traffic_delta=extra,
                            prior_sequences={"Vehicle 1":[m.depot.node_id,"a"]})
            self.assertEqual(a["plan"]["total_drive_seconds"],100)
            self.assertEqual(b["plan"]["total_drive_seconds"],130)
            self.assertEqual(b["predicted_matrix"]["travel_times_seconds"][0][1],130)
