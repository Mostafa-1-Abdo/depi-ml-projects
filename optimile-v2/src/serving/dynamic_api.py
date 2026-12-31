"""Local-only dynamic dispatch session API; bounded memory with signed, browser-held recovery."""
from __future__ import annotations

import secrets
import json
from copy import deepcopy
from threading import RLock
from time import monotonic
from typing import Any, Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from src.simulation import dynamic, traffic
from .dispatch_checkpoint import CheckpointCodec, MAX_TOKEN


class StartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    seed: dict[str, Any]


class ResumeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    checkpoint: str = Field(min_length=48, max_length=MAX_TOKEN)


class NewStop(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    packages: int = Field(ge=1, le=1000)
    volume_cm3: float = Field(gt=0, le=100_000_000)
    max_pkg_volume_cm3: float = Field(gt=0, le=100_000_000)
    tw_start_h: float | None = Field(None, ge=-24, le=48)
    tw_end_h: float | None = Field(None, ge=-24, le=48)


class EventRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=0)
    kind: Literal["complete", "cancel", "add", "traffic_sim", "traffic_clear", "traffic_live",
                  "traffic_auto_on", "traffic_auto_off", "traffic_auto_tick"]
    vehicle: str | None = Field(None, max_length=30)
    stop_id: str | None = Field(None, max_length=100)
    stop: NewStop | None = None
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)
    radius_m: float | None = Field(None, ge=100, le=1500)
    multiplier: float | None = Field(None, gt=1, le=5)



class PreparedDispatchStore:
    """Small, short-lived server-side cache keyed by an opaque plan ID."""
    def __init__(self, clock=None, limit=16, ttl=1800):
        self.clock = clock or monotonic
        self.limit, self.ttl = limit, ttl
        self.entries = {}
        self.lock = RLock()

    def _cleanup(self):
        now = self.clock()
        for key, (created, *_rest) in list(self.entries.items()):
            if now - created >= self.ttl:
                self.entries.pop(key)

    def remember(self, seed, snapshot, result):
        if result is None:
            return None
        with self.lock:
            self._cleanup()
            while len(self.entries) >= self.limit:
                self.entries.pop(next(iter(self.entries)))
            key = secrets.token_urlsafe(24)
            self.entries[key] = (self.clock(), json.loads(json.dumps(seed)), deepcopy(snapshot), deepcopy(result))
            return key

    def restore(self, seed, snapshot):
        with self.lock:
            self._cleanup()
            key = seed.get("prepared_id")
            if not isinstance(key, str):
                return None
            entry = self.entries.get(key)
            if entry is None:
                return None
            _, saved_seed, saved_snapshot, result = entry
            # Only reuse a result for identical input, capacity, windows and
            # actual cached traffic. Modified/expired/restored plans replan.
            if {k:v for k,v in seed.items() if k != "prepared_id"} != saved_seed or snapshot != saved_snapshot:
                return None
            return deepcopy(result)


def register_dynamic_routes(app, artifact_dir, load_graph, *, cache=None, prepared=None, checkpoint_key_path=None):
    sessions = {}
    ended = {}
    codec = None
    lock = RLock()

    def checkpoint_codec():
        nonlocal codec
        if codec is None:
            codec = CheckpointCodec(checkpoint_key_path() if checkpoint_key_path else None)
        return codec
    ttl = 7200
    refresh_interval = 600  # seconds, server-enforced; UI sends a local tick
    cache = cache or traffic.LiveTrafficCache(clock=lambda: monotonic())

    def live_available():
        return cache.available()

    def cleanup():
        now = monotonic()
        for key in list(ended):
            if now - ended[key] > 72 * 3600:
                ended.pop(key)
        for key in list(sessions):
            if now - sessions[key]["touched"] > ttl or now - sessions[key]["created"] > 4 * 3600:
                sessions.pop(key)

    def get_session(session_id):
        cleanup()
        item = sessions.get(session_id)
        if item is None:
            raise HTTPException(404, "Dispatch session expired or the server restarted. Restore your saved checkpoint.")
        item["touched"] = monotonic()
        return item

    def response(session_id, item):
        control = cache.status()
        if item.get("checkpoint_revision") != item["result"]["revision"] or not item.get("checkpoint"):
            item["checkpoint"] = checkpoint_codec().issue(session_id, item)
            item["checkpoint_revision"] = item["result"]["revision"]
        return {**item["result"], "session_id": session_id, "live_available": live_available(),
                "checkpoint": item["checkpoint"], "checkpoint_persistent": checkpoint_codec().persistent,
                "auto_live": item["auto_live"],
                "next_refresh_seconds": max(0, round(item["next_auto_at"] - monotonic())) if item["auto_live"] else None,
                "manual_refresh_seconds": control["manual_refresh_seconds"],
                "auto_error": item.get("auto_error"), "traffic_control": control}

    @app.post("/api/v2/dynamic/start")
    def start_dispatch(payload: StartRequest):
        with lock:
            cleanup()
            try:
                state = dynamic.start(payload.seed)
                graph = load_graph()
                auto = bool(payload.seed.get("live_enabled") and live_available())
                control = cache.status()
                start_warning = None
                if auto:
                    snapshot, control = cache.get(graph)
                    if snapshot:
                        state["traffic"] = snapshot
                    start_warning = control["error"]
                try:
                    result = prepared.restore(payload.seed, state["traffic"]) if prepared is not None else None
                    if result is None:
                        result = dynamic.plan(state, graph, artifact_dir())
                except ValueError as exc:
                    if state["traffic"]["source"] != "tomtom":
                        raise
                    state["traffic"] = {"source": "static"}
                    start_warning = str(exc)
                    result = dynamic.plan(state, graph, artifact_dir())
            except (ValueError, KeyError, TypeError, OSError, RuntimeError) as exc:
                raise HTTPException(422, str(exc)) from exc
            if len(sessions) >= 12:
                raise HTTPException(429, "Too many active local dispatches. End one before starting another.")
            sid = secrets.token_urlsafe(24)
            item = {"state": state, "result": result, "touched": monotonic(), "created": monotonic(),
                    "auto_live": auto and not control["quota_exhausted"],
                    "next_auto_at": monotonic() + (control["next_refresh_seconds"] or refresh_interval),
                    "auto_error": start_warning}
            sessions[sid] = item
            return response(sid, item)

    @app.post("/api/v2/dynamic/resume")
    def resume_dispatch(payload: ResumeRequest):
        with lock:
            cleanup()
            try:
                recovered = checkpoint_codec().restore(payload.checkpoint)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            sid = recovered["sid"]
            if sid in ended:
                raise HTTPException(409, "This dispatch was ended. Export your offline progress.")
            if sid in sessions:
                # Never overwrite an already-active newer revision.
                return response(sid, get_session(sid))
            if len(sessions) >= 12:
                raise HTTPException(429, "Too many active local dispatches. Try again shortly.")
            control = cache.status()
            auto = recovered["auto_live"] and live_available() and not control["quota_exhausted"]
            item = {"state": recovered["state"], "result": recovered["result"],
                    "touched": monotonic(), "created": monotonic(), "auto_live": auto,
                    "next_auto_at": monotonic() + (control["next_refresh_seconds"] or 0),
                    "auto_error": None}
            # Snapshot timing/geometry remain historical until a successful update.
            item["result"]["recovered_checkpoint"] = True
            sessions[sid] = item
            return response(sid, item)

    @app.post("/api/v2/dynamic/{session_id}/event")
    def dispatch_event(session_id: str, payload: EventRequest):
        with lock:
            item = get_session(session_id)
            if payload.revision != item["state"]["revision"]:
                raise HTTPException(409, "Dispatch has a newer update. Refresh its current state.")
            requested = payload.kind
            auto_tick = requested == "traffic_auto_tick"
            if auto_tick and (not item["auto_live"]
                              or item["result"]["metrics"]["pending"] == 0
                              or monotonic() < item["next_auto_at"]):
                # No traffic provider request, no replan, no revision change.
                return response(session_id, item)
            if requested == "traffic_auto_on" and item["auto_live"]:
                return response(session_id, item)
            try:
                event = payload.model_dump(exclude_none=True)
                if requested in ("traffic_auto_on", "traffic_auto_tick"):
                    event["kind"] = "traffic_live"
                elif requested == "traffic_auto_off":
                    event["kind"] = "traffic_clear"
                live = None
                if event["kind"] == "traffic_live":
                    if not live_available():
                        raise ValueError("Set OPTIMILE_TOMTOM_KEY on the local server to use live traffic.")
                    if item["result"]["metrics"]["pending"] == 0:
                        raise ValueError("No deliveries remaining; live traffic is not needed.")
                    try:
                        live, control = cache.get(load_graph(), force=requested == "traffic_live")
                    except traffic.TrafficCooldown as exc:
                        raise HTTPException(429, str(exc)) from exc
                    if control["quota_exhausted"]:
                        item["auto_live"] = False
                        item["auto_error"] = control["error"] or "Local free-pilot traffic limit reached."
                    if item["auto_live"]:
                        item["next_auto_at"] = monotonic() + (control["next_refresh_seconds"] or refresh_interval)
                    if live is None:
                        raise ValueError(control["error"] or "No usable live traffic snapshot is available.")
                    if control["error"]:
                        # A cached snapshot is usable for first planning, but a
                        # failed forced/automatic refresh must not report fresh data.
                        raise ValueError(control["error"])
                # A checkpoint consumes an already-planned leg; no graph or model load.
                graph = None if event["kind"] == "complete" else load_graph()
                state, result = dynamic.apply(item["state"], item["result"], event, graph, artifact_dir(), live)
            except (ValueError, KeyError, TypeError, OSError, RuntimeError) as exc:
                # A rejected event must not silently lose orders or mutate the prior plan.
                if auto_tick:
                    item["auto_error"] = str(exc)
                    item["next_auto_at"] = monotonic() + refresh_interval
                raise HTTPException(422, str(exc)) from exc
            item.update(state=state, result=result)
            item.pop("checkpoint_revision", None)
            if requested == "traffic_auto_on":
                item["auto_live"] = not cache.status()["quota_exhausted"]
            if event["kind"] in ("traffic_sim", "traffic_clear"):
                item["auto_live"] = False
            if event["kind"] == "traffic_live" and item["auto_live"]:
                item["next_auto_at"] = monotonic() + (cache.status()["next_refresh_seconds"] or refresh_interval)
            if event["kind"] in ("traffic_live", "traffic_sim", "traffic_clear"):
                item["auto_error"] = None
            return response(session_id, item)

    @app.get("/api/v2/dynamic/{session_id}")
    def current_dispatch(session_id: str):
        with lock:
            return response(session_id, get_session(session_id))

    @app.delete("/api/v2/dynamic/{session_id}")
    def end_dispatch(session_id: str):
        with lock:
            if sessions.pop(session_id, None) is not None:
                # Stop replay of explicitly ended sessions during this process.
                ended[session_id] = monotonic()
                while len(ended) > 256:
                    ended.pop(next(iter(ended)))
            return {"ended": True}
