/* Interactive, local checkpoint simulation, separate from the normal planner. */
"use strict";
window.DynamicDispatch = (() => {
  let initial = null,
    session = null,
    busy = false,
    orderPoint = null,
    trafficPoint = null,
    nextAutoAt = 0,
    nextManualAt = 0,
    picking = false,
    pickKind = null,
    storageAvailable = false;
  // Deliberate developer-only test surface; ordinary dispatches only show live controls.
  q("dynamic-test-traffic").hidden =
    new URLSearchParams(location.search).get("traffic_test") !== "1";
  const defaultLabels = [
    "Total duration",
    "Total drive",
    "Total service",
    "Expected finish",
    "Stops",
    "Vehicles",
  ];
  const dynamicLabels = [
    "Remaining duration",
    "Remaining drive",
    "Remaining service",
    "Expected finish",
    "Pending stops",
    "Active vehicles",
  ];
  const setLabels = (labels) =>
    q("kpis")
      .querySelectorAll("small")
      .forEach((x, i) => (x.textContent = labels[i]));
  const json = (body, method = "POST") => ({
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const basePath = () =>
    "/api/v2/dynamic/" + encodeURIComponent(session.session_id);
  const offline = window.OfflineDispatch;
  const canRemote = () => offline.online() && !offline.blocked && !offline.get()?.queue?.length;
  const setPlan = (data) => {
    if (session || busy) return;
    initial = data?.status === "feasible" && data.dynamic_seed ? data : null;
    q("dynamic-start").hidden = !initial;
    q("dynamic-start").disabled = !offline.online();
  };
  function selected() {
    return session?.fleet.find((v) => v.vehicle === q("dynamic-vehicle").value);
  }
  function vehicleControls() {
    const v = selected();
    const stopSelect = q("dynamic-cancel-stop");
    const old = stopSelect.value;
    stopSelect.replaceChildren();
    for (const row of v?.schedule || []) {
      const option = el("option", null, "#" + row.order + " · " + row.stop_id);
      option.value = row.stop_id;
      stopSelect.append(option);
    }
    if ([...stopSelect.options].some((o) => o.value === old))
      stopSelect.value = old;
    q("dynamic-vehicle-summary").textContent = v
      ? (v.schedule.length
          ? "Next #" +
            v.schedule[0].order +
            " · " +
            v.schedule[0].stop_id +
            " · "
          : "") +
        v.pending +
        " pending · " +
        v.completed +
        " completed · " +
        num(v.available_cm3 / 1000, 1) +
        " L free · " +
        clockETA(v.ready_seconds, session.departure_time)
      : "";
    const selectingOrder = picking && pickKind === "order";
    q("dynamic-pick-order").setAttribute(
      "aria-pressed",
      String(selectingOrder),
    );
    q("dynamic-pick-order").textContent = selectingOrder
      ? "Click a location on the map…"
      : orderPoint
        ? "Change delivery location"
        : "Pick delivery location";
    q("dynamic-order-point").classList.toggle(
      "location-selected",
      Boolean(orderPoint),
    );
    const remote = canRemote();
    q("dynamic-complete").disabled = busy || !v?.pending || (!remote && !storageAvailable);
    q("dynamic-orders").inert = !remote;
    q("dynamic-traffic").inert = !remote;
    q("dynamic-add").disabled = busy || !remote || !v || !orderPoint;
    q("dynamic-cancel").disabled = busy || !remote || !v?.pending;
    q("dynamic-apply-traffic").disabled = busy || !remote || !trafficPoint;
    q("dynamic-refresh").disabled = busy || !navigator.onLine;
    if (!remote) {
      DispatchMap.cancelPick();
      picking = false;
      pickKind = null;
    }
    trafficControls();
  }
  function trafficControls() {
    if (!session) return;
    const live = session.traffic.source === "tomtom";
    if (!canRemote()) {
      q("dynamic-auto").disabled = true;
      q("dynamic-live").hidden = true;
      q("dynamic-live-info").textContent = "Offline or unsynced progress · live traffic and order changes are paused.";
      return;
    }
    q("dynamic-auto").checked = session.auto_live || live;
    q("dynamic-auto").disabled =
      busy ||
      !session.live_available ||
      (!session.metrics.pending && !session.auto_live && !live);
    q("dynamic-live").hidden = (!session.auto_live && !live) || session.traffic_control?.manual_refresh_allowed === false;
    const manualWait = Math.max(
      0,
      Math.ceil((nextManualAt - Date.now()) / 1000),
    );
    q("dynamic-live").disabled =
      busy ||
      !session.live_available ||
      !session.metrics.pending ||
      manualWait > 0 ||
      session.traffic_control?.quota_exhausted;
    q("dynamic-live").textContent =
      manualWait > 0 ? "Refresh in " + manualWait + "s" : "Refresh now";
    q("dynamic-clear-traffic").hidden = session.traffic.source !== "simulated";
    q("dynamic-clear-traffic").disabled =
      busy || session.traffic.source !== "simulated";
    const pieces = [];
    if (!session.live_available)
      pieces.push(
        "Live traffic is not configured. See the project setup guide.",
      );
    else if (live) {
      const age = Date.now() - new Date(session.traffic.sampled_at).getTime();
      pieces.push(
        "Last update " +
          new Date(session.traffic.sampled_at).toLocaleTimeString(),
      );
      if (age > 900000)
        pieces.push(session.traffic_control?.manual_refresh_allowed === false ? "Snapshot expired — waiting for automatic update." : "Snapshot expired — refresh before replanning.");
      else if (session.auto_live && session.metrics.pending) {
        const seconds = Math.max(
          0,
          Math.ceil((nextAutoAt - Date.now()) / 1000),
        );
        pieces.push("Next update in " + Math.ceil(seconds / 60) + " min");
      }
      if (session.traffic.reordered_vehicles !== undefined)
        pieces.push(
          session.traffic.reordered_vehicles + " delivery sequences changed",
        );
    } else if (session.traffic.source === "simulated")
      pieces.push("Test congestion active; live traffic off.");
    else if (session.auto_live)
      pieces.push(
        "Live updates enabled; static estimates until a successful snapshot.",
      );
    else
      pieces.push(
        "Using static road estimates. Enable live traffic to update automatically.",
      );
    if (session.auto_live && !session.metrics.pending)
      pieces.push("All deliveries processed; automatic updates paused.");
    if (session.auto_error) pieces.push(session.auto_error);
    q("dynamic-live-info").textContent = pieces.join(" · ");
  }
  function setBusy(value) {
    busy = value;
    for (const control of q("dynamic-controls").querySelectorAll(
      "button,input,select",
    ))
      control.disabled = value;
    q("dynamic-start").disabled = value || !offline.online();
    q("dynamic-refresh").disabled = value || !navigator.onLine;
    q("plan-form").inert = value || Boolean(session) || !offline.online();
    q("saved-link").disabled = value || Boolean(session);
    q("reset-routes").disabled = value || Boolean(session);
    q("replay-routes").disabled = value || Boolean(session);
    if (!value && session) vehicleControls();
  }
  function eventLog(message, error = false) {
    q("dynamic-event-log").textContent = message;
    notice(message, error);
  }
  function render(data, preserveView = false) {
    session = data;
    nextAutoAt =
      Date.now() + Math.max(0, data.next_refresh_seconds || 0) * 1000;
    nextManualAt =
      Date.now() + Math.max(0, data.manual_refresh_seconds || 0) * 1000;
    q("planner-traffic-refresh").hidden = true;
    q("plan-form").hidden = true;
    q("dynamic-controls").hidden = false;
    q("dynamic-panel").hidden = false;
    q("manifest-panel").hidden = true;
    q("draft-panel").hidden = true;
    q("dynamic-start").hidden = true;
    q("manifest-link").hidden = true;
    q("reset-routes").hidden = true;
    q("page-title").textContent = "Manage dispatch";
    q("planner-subtitle").textContent =
      "Replan the remaining deliveries as conditions change.";
    q("kpis").hidden = false;
    setLabels(dynamicLabels);
    const m = data.metrics;
    setKPIs([
      duration(m.remaining_duration_seconds),
      duration(m.remaining_drive_seconds),
      duration(m.remaining_service_seconds),
      clockETA(m.finish_seconds, data.departure_time),
      num(m.pending),
      num(m.active_vehicles),
    ]);
    q("map-stage").textContent = "Dynamic dispatch · " + m.pending + " pending";
    const t = data.traffic;
    q("map-data-scope").textContent =
      t.source === "simulated"
        ? "Simulated congestion · " +
          t.multiplier +
          "× within area · " +
          duration(m.traffic_delay_seconds) +
          " estimated added delay"
        : t.source === "tomtom"
          ? "TomTom snapshot · " +
            t.usable_samples +
            "/" +
            t.attempted +
            " probes · " +
            t.matched_edges +
            " matched directed edges · " +
            new Date(t.sampled_at).toLocaleTimeString()
          : "Simulation · Static road estimates · No live tracking";
    if (!canRemote() || (data.recovered_checkpoint && data.traffic.source === "tomtom"))
      q("map-data-scope").textContent = "Saved travel estimates · await a fresh traffic update.";
    q("dynamic-progress").textContent =
      data.completed.length +
      " completed · " +
      data.pending.length +
      " pending · " +
      data.cancelled.length +
      " cancelled";
    const vehicleSelect = q("dynamic-vehicle"),
      old = vehicleSelect.value;
    vehicleSelect.replaceChildren();
    const cards = q("dynamic-fleet-cards");
    cards.replaceChildren();
    for (const v of data.fleet) {
      const option = el("option", null, v.vehicle);
      option.value = v.vehicle;
      vehicleSelect.append(option);
      const card = el("button", "vehicle-card");
      card.type = "button";
      card.style.setProperty("--vehicle", v.color);
      card.append(
        el("strong", null, v.vehicle),
        el(
          "span",
          null,
          v.pending + " remaining · " + v.completed + " completed",
        ),
        el(
          "small",
          null,
          "Checkpoint " +
            clockETA(v.ready_seconds, data.departure_time) +
            " · " +
            num(v.available_cm3 / 1000, 1) +
            " L free",
        ),
        el(
          "small",
          null,
          "Expected finish " + clockETA(v.finish_seconds, data.departure_time),
        ),
      );
      card.onclick = () => {
        vehicleSelect.value = v.vehicle;
        vehicleControls();
        DispatchMap.selectVehicle(v.vehicle);
        q("dynamic-controls").scrollIntoView({
          behavior: "smooth",
          block: "start",
        });
      };
      cards.append(card);
    }
    if ([...vehicleSelect.options].some((o) => o.value === old))
      vehicleSelect.value = old;
    const rows = q("dynamic-table");
    rows.replaceChildren();
    for (const row of data.pending) {
      const tr = el("tr", "stop-row");
      tr.tabIndex = 0;
      for (const x of [
        row.order,
        row.vehicle,
        row.stop_id,
        row.packages,
        clockETA(row.arrival_seconds, data.departure_time),
        mins(row.service_seconds),
        row.has_time_window
          ? clockETA(row.tw_start_h * 3600, data.departure_time) +
            "–" +
            clockETA(row.tw_end_h * 3600, data.departure_time)
          : "Anytime",
      ])
        tr.append(el("td", null, String(x)));
      const status = el("td"),
        late = row.lateness_seconds > 0;
      status.append(
        el(
          "span",
          "stop-pill " + (late ? "late" : "neutral"),
          late ? "Late estimate" : "Pending",
        ),
      );
      tr.append(status);
      tr.onclick = () => DispatchMap.focusStop(row.stop_id);
      tr.onkeydown = (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          DispatchMap.focusStop(row.stop_id);
        }
      };
      rows.append(tr);
    }
    for (const row of data.history || []) {
      const tr = el("tr");
      for (const x of [
        row.order ?? "—",
        row.vehicle,
        row.stop_id,
        String(row.packages),
        "—",
        "—",
        "—",
      ])
        tr.append(el("td", null, x));
      const cell = el("td"),
        completed = row.status === "completed";
      cell.append(
        el(
          "span",
          "stop-pill " + (completed ? "ontime" : "neutral"),
          completed
            ? "Completed · " +
                clockETA(row.checkpoint_seconds, data.departure_time)
            : "Cancelled",
        ),
      );
      tr.append(cell);
      rows.append(tr);
    }
    DispatchMap.configureCoverage(catalog?.routing_bounds, true);
    if (!offline.online()) DispatchMap.useOffline();
    DispatchMap.render(data, false, false, preserveView);
    if (orderPoint) DispatchMap.showPickedPoint(orderPoint.lat, orderPoint.lng);
    vehicleControls();
  }
  async function begin() {
    if (!initial || busy || session || isSolving || !offline.online()) return;
    setBusy(true);
    notice("Starting local dispatch simulation…");
    try {
      const data = await api(
        "/api/v2/dynamic/start",
        json({ seed: initial.dynamic_seed }),
      );
      orderPoint = trafficPoint = null;
      try {
        await offline.flush();
        await offline.storeActive(data, initial, catalog);
        storageAvailable = true;
      } catch {
        storageAvailable = false;
      }
      q("dynamic-order-point").textContent =
        "Click a street on the map to place a new delivery.";
      q("dynamic-traffic-point").textContent = "No area selected";
      render(data);
      eventLog(
        storageAvailable
          ? (data.checkpoint_persistent
            ? "Dispatch saved on this device. Complete stops even without a connection."
            : "Dispatch saved on this device. If server recovery fails, export offline progress.")
          : "Dispatch started online. Offline storage is unavailable on this device.",
      );
    } catch (err) {
      notice(err.message, true);
    } finally {
      setBusy(false);
    }
  }
  async function send(event, message) {
    if (!session || busy || !canRemote()) return false;
    setBusy(true);
    picking = false;
    pickKind = null;
    DispatchMap.cancelPick();
    const previousRevision = session.revision;
    const trafficUpdate = [
      "traffic_live",
      "traffic_auto_on",
      "traffic_auto_tick",
    ].includes(event.kind);
    notice(
      trafficUpdate
        ? "Refreshing live traffic…"
        : event.kind === "complete"
          ? "Completing delivery…"
          : "Replanning remaining deliveries…",
    );
    try {
      const data = await api(
        basePath() + "/event",
        json({ ...event, revision: session.revision }),
      );
      try {
        if (storageAvailable) await offline.storeActive(data, initial, catalog);
      } catch {
        storageAvailable = false;
      }
      if (
        event.kind === "traffic_auto_tick" &&
        data.revision === previousRevision
      ) {
        session = data;
        nextAutoAt =
          Date.now() + Math.max(0, data.next_refresh_seconds || 0) * 1000;
        nextManualAt =
          Date.now() + Math.max(0, data.manual_refresh_seconds || 0) * 1000;
        trafficControls();
        notice("Live traffic monitoring active.");
      } else {
        render(data, event.kind === "complete");
        eventLog(
          trafficUpdate && data.traffic.source === "tomtom"
            ? message +
                " · " +
                (data.traffic.reordered_vehicles ?? 0) +
                " vehicle stop orders changed."
            : message,
        );
      }
      return true;
    } catch (err) {
      if (trafficUpdate) {
        // Fetch local status (not provider data) to honour any server retry delay.
        try {
          session = await api(basePath());
          if (storageAvailable) {
            try { await offline.storeActive(session, initial, catalog); }
            catch { storageAvailable = false; }
          }
          nextAutoAt =
            Date.now() + Math.max(30, session.next_refresh_seconds || 0) * 1000;
          nextManualAt =
            Date.now() +
            Math.max(0, session.manual_refresh_seconds || 0) * 1000;
        } catch {
          nextAutoAt = Date.now() + 600000;
        }
      }
      eventLog("Update not applied · " + err.message, true);
      return false;
    } finally {
      setBusy(false);
    }
  }
  function supported(lat, lng) {
    const b = catalog?.routing_bounds;
    return (
      b && lat >= b.south && lat <= b.north && lng >= b.west && lng <= b.east
    );
  }
  function choose(kind) {
    if (busy || !session || !canRemote()) return;
    picking = true;
    pickKind = kind;
    if (kind === "order") {
      orderPoint = null;
      DispatchMap.clearPickedPoint();
      q("dynamic-order-point").textContent =
        "Selecting location… click a street inside Cairo.";
    }
    vehicleControls();
    notice("Click a street inside the outlined Cairo routing area.");
    q("map-wrap").scrollIntoView({ behavior: "smooth", block: "center" });
    DispatchMap.pickLocation((lat, lng) => {
      picking = false;
      pickKind = null;
      if (!supported(lat, lng)) {
        if (kind === "order")
          q("dynamic-order-point").textContent =
            "Outside service area. Pick a Cairo street.";
        vehicleControls();
        notice(
          "Choose a location inside the outlined Cairo routing area.",
          true,
        );
        return;
      }
      const point = {
        lat: Number(lat.toFixed(6)),
        lng: Number(lng.toFixed(6)),
      };
      if (kind === "order") {
        orderPoint = point;
        q("dynamic-order-point").textContent =
          "✓ Location selected · " + point.lat + ", " + point.lng;
        DispatchMap.showPickedPoint(point.lat, point.lng);
      } else {
        trafficPoint = point;
        q("dynamic-traffic-point").textContent = point.lat + ", " + point.lng;
      }
      vehicleControls();
      notice("Location selected. Apply the change when ready.");
    });
  }
  function relativeWindow() {
    const a = q("dynamic-window-start").value,
      b = q("dynamic-window-end").value;
    if (!a && !b) return {};
    if (!a || !b || b <= a)
      throw Error("Enter both window times with closing after opening.");
    const minutes = (x) => {
      const [h, m] = x.split(":").map(Number);
      return h * 60 + m;
    };
    const departure = minutes(session.departure_time);
    return {
      tw_start_h: (minutes(a) - departure) / 60,
      tw_end_h: (minutes(b) - departure) / 60,
    };
  }
  q("dynamic-start").onclick = begin;
  q("dynamic-vehicle").onchange = vehicleControls;
  q("dynamic-cancel-stop").onchange = () => {
    const id = q("dynamic-cancel-stop").value;
    if (id) DispatchMap.focusStop(id);
  };
  async function completeNext() {
    if (!session || busy || !selected()?.schedule.length) return;
    const v = selected(), row = v.schedule[0];
    if (!storageAvailable) {
      if (!canRemote()) return eventLog("Offline storage is unavailable. Connect before completing a stop.", true);
      await send({kind: "complete", vehicle: v.vehicle, stop_id: row.stop_id},
        "Stop completed. Remaining routes recalculated from the vehicle checkpoint.");
      return;
    }
    setBusy(true);
    try {
      // Save the precise next stop first. If the network is lost during POST,
      // the event survives reload and will be reconciled by identity.
      await offline.queueNext(v.vehicle, row.stop_id, row.order);
      render(offline.projected(), true);
      eventLog("Stop completed locally. Progress saved on this device.");
    } catch (error) {
      eventLog(error.message, true);
      return;
    } finally {
      setBusy(false);
    }
    if (offline.online() && !offline.blocked) sync();
  }
  async function sync(force = false) {
    if (!session || busy || !navigator.onLine || (!force && !offline.online())) return;
    if (!storageAvailable) {
      setBusy(true);
      try { render(await api(basePath()), true); eventLog("Dispatch status refreshed."); }
      catch (error) { eventLog(error.message, true); }
      finally { setBusy(false); }
      return;
    }
    const record = offline.get();
    if (!record?.active || record.active.session_id !== session.session_id) return;
    const queue = record.queue.slice();
    setBusy(true);
    try {
      let current;
      try { current = await api(basePath()); }
      catch (error) {
        if (error.status !== 404) throw error;
        if (!record.active.checkpoint) {
          throw Object.assign(Error("Server session expired. Export your saved offline progress."), {conflict: true});
        }
        try {
          current = await api("/api/v2/dynamic/resume", json({checkpoint: record.active.checkpoint}));
        } catch (resumeError) {
          if ([409, 422].includes(resumeError.status)) resumeError.conflict = true;
          throw resumeError;
        }
      }
      for (const event of queue) {
        const existing = current.history.find((r) => r.stop_id === event.stop_id);
        if (existing) {
          if (existing.status === "completed" && existing.vehicle === event.vehicle && existing.order === event.order)
            continue; // Previous response may have been lost; do not complete a second stop.
          throw Object.assign(Error("Saved delivery conflicts with server progress. Export your offline progress."), {conflict: true});
        }
        const first = current.fleet.find((v) => v.vehicle === event.vehicle)?.schedule[0];
        if (!first || first.stop_id !== event.stop_id || first.order !== event.order)
          throw Object.assign(Error("Server route order changed. Local progress is preserved; retry or export it."), {conflict: true});
        current = await api(basePath() + "/event", json({kind: "complete",
          vehicle: event.vehicle, stop_id: event.stop_id, revision: current.revision}));
      }
      // One durable transaction removes the queue only after every event has
      // been confirmed. An interrupted sync safely repeats by stop identity.
      await offline.commitSynced(current, queue);
      offline.setBlocked(false);
      render(current, true);
      eventLog(queue.length ? "Offline deliveries synchronized successfully." : "Dispatch status refreshed.");
    } catch (error) {
      if (error.conflict || error.status === 409 || error.status === 422) offline.setBlocked(true);
      eventLog("Sync not completed · " + error.message, true);
    } finally {
      setBusy(false);
      offline.updateStatus();
    }
  }
  q("dynamic-complete").onclick = completeNext;
  q("dynamic-pick-order").onclick = () => choose("order");
  q("dynamic-pick-traffic").onclick = () => choose("traffic");
  q("dynamic-add-form").onsubmit = async (e) => {
    e.preventDefault();
    if (!orderPoint || busy || !selected() || !canRemote()) return;
    try {
      const ok = await send(
        {
          kind: "add",
          vehicle: selected().vehicle,
          stop: {
            ...orderPoint,
            packages: Number(q("dynamic-packages").value),
            volume_cm3: Number(q("dynamic-volume").value) * 1000,
            max_pkg_volume_cm3:
              (q("dynamic-largest").value === ""
                ? Number(q("dynamic-volume").value) /
                  Number(q("dynamic-packages").value)
                : Number(q("dynamic-largest").value)) * 1000,
            ...relativeWindow(),
          },
        },
        "New order loaded onto selected vehicle. Remaining stops reoptimized.",
      );
      if (ok) {
        orderPoint = null;
        DispatchMap.clearPickedPoint();
        q("dynamic-order-point").textContent =
          "Click a street on the map to place a new delivery.";
        vehicleControls();
      }
    } catch (err) {
      notice(err.message, true);
    }
  };
  q("dynamic-cancel").onclick = () => {
    if (!selected()?.pending || busy) return;
    send(
      { kind: "cancel", stop_id: q("dynamic-cancel-stop").value },
      "Order cancelled. Its parcel stays aboard; remaining stops reoptimized.",
    );
  };
  q("dynamic-traffic-form").onsubmit = (e) => {
    e.preventDefault();
    if (!trafficPoint || busy) return;
    send(
      {
        kind: "traffic_sim",
        ...trafficPoint,
        radius_m: Number(q("dynamic-radius").value),
        multiplier: Number(q("dynamic-slowdown").value),
      },
      "Simulated congestion applied. Driving times and remaining routes updated.",
    );
  };
  q("dynamic-clear-traffic").onclick = () =>
    send(
      { kind: "traffic_clear" },
      "Traffic scenario cleared. Remaining routes use static road estimates.",
    );
  q("dynamic-auto").onchange = () => {
    const enabled = q("dynamic-auto").checked;
    send(
      { kind: enabled ? "traffic_auto_on" : "traffic_auto_off" },
      enabled
        ? "Live traffic enabled. Automatic updates every 10 minutes."
        : "Live traffic switched off. Estimates now use static roads.",
    );
  };
  q("dynamic-live").onclick = () =>
    send(
      { kind: "traffic_live" },
      "Live road speeds refreshed; remaining times updated.",
    );
  function autoTick() {
    if (
      !session ||
      !canRemote() ||
      !session.auto_live ||
      !session.metrics.pending ||
      busy ||
      picking ||
      document.visibilityState !== "visible" ||
      q("planner").hidden
    )
      return;
    trafficControls();
    if (Date.now() >= nextAutoAt)
      send({ kind: "traffic_auto_tick" }, "Automatic traffic update received.");
  }
  // This timer only requests local server-controlled ticks. No provider poll
  // is sent when the tab is hidden, dispatch ended or live mode is off.
  setInterval(autoTick, 15000);
  setInterval(() => {
    if (session) trafficControls();
  }, 1000);
  document.addEventListener("visibilitychange", autoTick);
  q("dynamic-refresh").onclick = () => sync(true);
  q("offline-retry").onclick = () => { if (session) sync(true); };
  window.addEventListener("online", () => { if (session) sync(true); });
  setInterval(() => {
    if (session && navigator.onLine && !offline.blocked &&
        (offline.get()?.queue.length || !offline.online())) sync(true);
  }, 20000);
  q("dynamic-end").onclick = async () => {
    if (!session || busy) return;
    const unsynced = offline.get()?.queue.length || 0;
    const prompt = unsynced
      ? "Discard this dispatch and its unsynced completions? Export progress first if you need to keep it."
      : "Return to the original plan? Current dispatch progress will be discarded and automatic traffic updates will stop.";
    if (!confirm(window.OptiI18n.t(prompt))) return;
    setBusy(true);
    DispatchMap.cancelPick();
    try {
      if (offline.online()) await api(basePath(), { method: "DELETE" });
      if (offline.get()?.active?.session_id === session.session_id) await offline.clearActive(session.session_id);
    } catch (err) {
      eventLog(err.message, true);
      setBusy(false);
      return;
    }
    storageAvailable = false;
    offline.setBlocked(false);
    session = null;
    nextAutoAt = nextManualAt = 0;
    picking = false;
    pickKind = null;
    DispatchMap.clearPickedPoint();
    orderPoint = trafficPoint = null;
    q("dynamic-controls").hidden = true;
    q("dynamic-panel").hidden = true;
    q("plan-form").hidden = false;
    q("page-title").textContent = "Plan deliveries";
    q("planner-subtitle").textContent = "Choose stops and prepare your fleet.";
    q("map-data-scope").textContent =
      "Central Cairo · Simulation estimates · Static roads";
    setLabels(defaultLabels);
    setBusy(false);
    DispatchMap.configureCoverage(
      catalog?.routing_bounds,
      q("input-mode").value !== "catalog",
    );
    renderPlan(initial, false);
    notice("Simulation ended. Original delivery plan restored.");
    applyConnectivity();
  };
  function restore(record) {
    initial = record.plan;
    storageAvailable = true;
    orderPoint = trafficPoint = null;
    render(offline.projected(record));
    setBusy(false);
    eventLog(offline.online()
      ? "Saved dispatch opened. Checking server progress."
      : "Saved dispatch opened offline. You can complete the next stops.");
    if (offline.online()) sync(true);
  }
  function connectivityChanged() {
    if (!session) return;
    if (!offline.online()) {
      DispatchMap.useOffline();
      q("map-data-scope").textContent = "Offline · saved travel estimates; live traffic paused.";
    }
    if (!busy) vehicleControls();
  }
  return { setPlan, restore, connectivityChanged, isActive: () => Boolean(session || busy) };
})();
