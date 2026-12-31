"use strict";
const q = (id) => document.getElementById(id),
  el = (tag, cls, text) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    return n;
  };
const num = (x, d = 0) =>
  Number.isFinite(x)
    ? x.toLocaleString("en-US", {
        maximumFractionDigits: d,
        minimumFractionDigits: d,
      })
    : "—";
const duration = (s) => {
  if (!Number.isFinite(s)) return "—";
  const m = Math.round(s / 60);
  return m >= 60 ? Math.floor(m / 60) + "h " + (m % 60) + "m" : m + "m";
};
const mins = (s) => (Number.isFinite(s) ? num(s / 60, 1) + " min" : "—");
function clockETA(seconds, departure) {
  if (!Number.isFinite(seconds)) return "—";
  if (!departure) return duration(seconds);
  const [h, m] = departure.split(":").map(Number),
    total = h * 60 + m + Math.round(seconds / 60),
    days = Math.floor(total / 1440),
    within = ((total % 1440) + 1440) % 1440,
    hour = String(Math.floor(within / 60)).padStart(2, "0"),
    minute = String(within % 60).padStart(2, "0");
  return (
    hour + ":" + minute + (days ? (days > 0 ? " +" : " ") + days + "d" : "")
  );
}
let catalog = null,
  last = null,
  customCSV = null,
  showBaseline = false,
  manifestRows = [],
  estimatedDutyHours = null,
  draftDepot = null,
  draftStops = [],
  draftAction = "depot",
  draftCounter = 0,
  drafting = false,
  individualValues = [],
  requestGeneration = 0,
  previewData = null,
  isSolving = false,
  plannerRequest = null,
  plannerDueAt = 0,
  plannerManualAt = 0;
const plannerReceivedAt = new WeakMap();
async function api(path, options = {}) {
  let res;
  try {
    res = await fetch(path, options);
  } catch (error) {
    OfflineDispatch.setReachable(false);
    throw Object.assign(Error("Network connection unavailable."), { network: true });
  }
  let body;
  try { body = await res.json(); }
  catch {
    const message = res.ok ? "Invalid server response." : "Server temporarily unavailable.";
    throw Object.assign(Error(message), {status: res.status});
  }
  if (!res.ok)
    throw Object.assign(Error(typeof body.detail === "string"
      ? body.detail : JSON.stringify(body.detail)), {status: res.status});
  OfflineDispatch.setReachable(true);
  return body;
}

function notice(text, error = false) {
  q("notice").textContent = text;
  q("notice").classList.toggle("error", error);
}
q("baseline").onclick = () => {
  showBaseline = !showBaseline;
  q("baseline").setAttribute("aria-pressed", String(showBaseline));
  DispatchMap.setCompare(showBaseline);
  if (showBaseline)
    q("map-wrap").scrollIntoView({ behavior: "smooth", block: "center" });
};
const theme = q("theme");
function setTheme(dark) {
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  theme.setAttribute("aria-pressed", String(dark));
  theme.setAttribute(
    "aria-label",
    dark ? "Switch to light mode" : "Switch to dark mode",
  );
  q("brand-logo").src = dark ? "/brand/logo-dark.png" : "/brand/logo-light.png";
  DispatchMap.themeChanged();
  requestAnimationFrame(() => DispatchMap.fit());
  try {
    localStorage.setItem("optimile-theme", dark ? "dark" : "light");
  } catch (e) {}
}
theme.onclick = () =>
  setTheme(document.documentElement.dataset.theme !== "dark");
try {
  setTheme(localStorage.getItem("optimile-theme") !== "light");
} catch (e) {
  setTheme(true);
}
function downloadFile(contents, type, name) {
  const url = URL.createObjectURL(new Blob([contents], { type })),
    a = el("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
function filteredRows() {
  const v = q("vehicle-filter").value,
    search = q("stop-filter").value.trim().toLowerCase();
  return manifestRows.filter(
    (r) =>
      (!v || r.vehicle === v) &&
      (!search || r.id.toLowerCase().includes(search)),
  );
}
function renderManifest() {
  const body = q("stops-table");
  body.replaceChildren();
  const filtered = filteredRows();
  q("visible-stops").textContent =
    `${filtered.length} / ${manifestRows.length} stops`;
  for (const r of filtered) {
    const tr = el("tr", "stop-row");
    tr.tabIndex = 0;
    tr.setAttribute("aria-label", "Show " + r.id + " on map");
    tr.onclick = () => DispatchMap.focusStop(r.id);
    tr.onkeydown = (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        DispatchMap.focusStop(r.id);
      }
    };
    for (const v of [
      r.order,
      r.vehicle,
      r.id,
      r.packages,
      r.service,
      r.eta,
      r.window,
    ])
      tr.append(el("td", null, v));
    const td = el("td"),
      pill = el(
        "span",
        r.hasWindow && r.late === true
          ? "stop-pill late"
          : r.hasWindow && r.late === false
            ? "stop-pill ontime"
            : "stop-pill neutral",
        !r.hasWindow
          ? "No window"
          : r.late === true
            ? "Late estimate"
            : r.late === false
              ? "On schedule"
              : "Not evaluated",
      );
    td.append(pill);
    tr.append(td);
    body.append(tr);
  }
}
q("vehicle-filter").onchange = () => {
  renderManifest();
  DispatchMap.selectVehicle(q("vehicle-filter").value);
};
q("stop-filter").oninput = renderManifest;
q("download-csv").onclick = () => {
  if (!last) return;
  const quote = (v) => {
    let text = String(v ?? "");
    if (/^[=+@-]/.test(text)) text = "'" + text;
    return '"' + text.replaceAll('"', '""') + '"';
  };
  const rows = [
    [
      "order",
      "vehicle",
      "stop_id",
      "packages",
      "estimated_service",
      "estimated_arrival",
      "delivery_window",
      "late_estimate",
    ],
    ...manifestRows.map((r) => [
      r.order,
      r.vehicle,
      r.id,
      r.packages,
      r.service,
      r.eta,
      r.window,
      r.late,
    ]),
  ];
  downloadFile(
    rows.map((row) => row.map(quote).join(",")).join("\r\n"),
    "text/csv",
    last.route_id + "-manifest.csv",
  );
};
function costEstimate() {
  const raw = q("hour-cost").value,
    rate = Number(raw);
  q("cost-total").textContent =
    raw !== "" &&
    Number.isFinite(rate) &&
    rate >= 0 &&
    Number.isFinite(estimatedDutyHours)
      ? num(estimatedDutyHours * rate, 2) + " EGP"
      : "—";
}
q("hour-cost").oninput = costEstimate;
function scheduleMetrics(schedules, data) {
  const container = q("operations-summary");
  container.replaceChildren();
  estimatedDutyHours = null;
  costEstimate();
  if (!schedules.length) return;
  const all = schedules.flatMap((s) => s.stops || []);
  const known =
    schedules.length === data.routes.length &&
    schedules.every((s) => Number.isFinite(s.completion_seconds));
  const peak = known
    ? Math.max(...schedules.map((s) => s.completion_seconds))
    : null;
  estimatedDutyHours = known
    ? schedules.reduce((n, s) => n + s.completion_seconds, 0) / 3600
    : null;
  costEstimate();
  const deliveryStops = data.stops.filter((p) => !p.depot);
  const service = deliveryStops.every((p) => Number.isFinite(p.service_seconds))
    ? deliveryStops.reduce((n, p) => n + p.service_seconds, 0)
    : null;
  const waiting = all.every((p) => Number.isFinite(p.wait_seconds))
    ? all.reduce((n, p) => n + p.wait_seconds, 0)
    : null;
  const late = all.every((p) => Number.isFinite(p.lateness_seconds))
    ? all.filter((p) => p.lateness_seconds > 0).length
    : null;
  for (const [value, label] of [
    [duration(peak), "EST. COMPLETION"],
    [duration(service), "TOTAL SERVICE"],
    [duration(waiting), "TOTAL WAITING"],
    [num(late), "LATE STOPS (EST.)"],
  ]) {
    const card = el("div");
    card.append(el("small", null, label), el("strong", null, value));
    container.append(card);
  }
}
function setKPIs(values) {
  q("kpis")
    .querySelectorAll("strong")
    .forEach((n, i) => (n.textContent = values[i] ?? "—"));
}
function renderPlan(data, animate = false, preserveView = false, saveOffline = true) {
  last = data;
  if (saveOffline && data.status === "feasible") {
    OfflineDispatch.storePlan(data, catalog).catch(() => {
      // Online planning remains usable even when browser storage is disabled.
      notice("Route is ready, but this device could not save it for offline use.", true);
    });
  }
  const trafficControl = data.traffic_control;
  if (!plannerReceivedAt.has(data)) plannerReceivedAt.set(data, Date.now());
  const checkedAt = plannerReceivedAt.get(data);
  plannerDueAt =
    checkedAt + (trafficControl?.next_refresh_seconds ?? 600) * 1000;
  plannerManualAt =
    checkedAt + (trafficControl?.manual_refresh_seconds ?? 0) * 1000;
  plannerTrafficControls();
  window.DynamicDispatch?.setPlan(data);
  q("reset-routes").hidden = false;
  SavedDispatches.setCurrent(data.status === "feasible" ? data : null);
  drafting = false;
  showBaseline = false;
  q("baseline").disabled = !data.map?.baseline;
  q("baseline").hidden = !data.map?.baseline;
  q("baseline").setAttribute("aria-pressed", "false");
  q("download").disabled = false;
  q("download-csv").disabled = data.status !== "feasible";
  DispatchMap.render(
    data,
    false,
    animate && data.status === "feasible",
    preserveView,
  );
  const feasible = data.status === "feasible";
  q("kpis").hidden = !feasible;
  if (!preserveView) requestAnimationFrame(() => DispatchMap.fit());
  q("manifest-panel").hidden = !feasible;
  q("manifest-link").hidden = !feasible;
  q("map-stage").textContent = feasible ? "Routes ready" : "Review dispatch";
  if (feasible) q("draft-panel").hidden = true;
  const p = data.plan,
    cards = q("vehicle-cards"),
    filter = q("vehicle-filter");
  cards.replaceChildren();
  filter.replaceChildren(el("option", null, "All vehicles"));
  filter.options[0].value = "";
  q("stop-filter").value = "";
  manifestRows = [];
  q("operations-summary").replaceChildren();
  estimatedDutyHours = null;
  costEstimate();
  if (data.status !== "feasible") {
    setKPIs(["—", "—", "—", "—", "0", "0"]);
    q("plan-description").textContent =
      p.reason ||
      "No feasible plan found. Try more capacity or disable hard windows.";
    renderManifest();
    return;
  }
  const routes = data.routes,
    drive = p.total_drive_seconds ?? p.drive_seconds ?? p.schedule?.drive_seconds,
    assigned = routes.reduce((n, r) => n + r.sequence.length - 1, 0);
  setKPIs(["—", duration(drive), "—", "—", num(assigned), num(routes.length)]);
  let msg = "Dispatch optimized. ";
  if (data.synthetic_driver_drive_seconds > 0) {
    const saving =
      ((data.synthetic_driver_drive_seconds -
        data.simulated_reference_drive_seconds) /
        data.synthetic_driver_drive_seconds) *
      100;
    msg += `Synthetic reference saving: ${num(saving, 1)}% vs simulated driver. `;
  } else
    msg +=
      data.input_kind !== "simulation"
        ? "Custom local input — no reference score. "
        : "Fleet drive time is the sum across vehicles. ";
  if (p.capacity_only)
    msg +=
      "Arrival estimates are diagnostic; delivery windows were not enforced. ";
  // A persistent concise pilot disclosure appears beneath the map.
  msg = msg.trim();
  q("plan-description").textContent = msg;
  const scheduled = [],
    schedules = new Map((p.vehicle_routes || []).map((v) => [v.vehicle_id, v]));
  for (const r of routes) {
    const v = schedules.get(r.vehicle),
      sc =
        v?.schedule ||
        v?.diagnostic_schedule ||
        (!p.vehicle_routes ? p.schedule : null);
    if (sc) scheduled.push(sc);
    const option = el("option", null, r.vehicle);
    option.value = r.vehicle;
    filter.append(option);
    const card = el("button", "vehicle-card");
    card.type = "button";
    card.style.setProperty("--vehicle", r.color);
    card.append(
      el("strong", null, r.vehicle),
      el(
        "span",
        null,
        `${r.sequence.length - 1} stops · ${duration(v?.drive_seconds ?? drive)} drive`,
      ),
      el(
        "small",
        null,
        `${v ? num(v.capacity_utilization_pct, 0) + "% capacity · " : ""}${sc ? duration(sc.completion_seconds) + " complete" : "ETA unavailable"}`,
      ),
    );
    card.onclick = () => {
      filter.value = filter.value === r.vehicle ? "" : r.vehicle;
      filter.dispatchEvent(new Event("change"));
    };
    cards.append(card);
    const indexed = new Map((sc?.stops || []).map((s) => [s.stop_id, s]));
    let order = 0;
    for (const id of r.sequence.slice(1)) {
      order++;
      const s = data.stops.find((x) => x.id === id),
        t = indexed.get(id);
      manifestRows.push({
        order,
        vehicle: r.vehicle,
        id,
        packages: s.packages,
        service: mins(s.service_seconds),
        eta: t ? clockETA(t.arrival_seconds, data.departure_time) : "—",
        window: s.has_time_window
          ? `${clockETA(s.tw_start_h * 3600, data.departure_time)}–${clockETA(s.tw_end_h * 3600, data.departure_time)}`
          : "Anytime",
        hasWindow: s.has_time_window,
        late: Number.isFinite(t?.lateness_seconds)
          ? t.lateness_seconds > 0
          : null,
      });
    }
  }
  const scheduleKnown =
    scheduled.length === routes.length &&
    scheduled.every((sc) => Number.isFinite(sc.completion_seconds));
  const complete = scheduleKnown
    ? Math.max(...scheduled.map((sc) => sc.completion_seconds))
    : null;
  const totalDuration = scheduleKnown
    ? scheduled.reduce((total, sc) => total + sc.completion_seconds, 0)
    : null;
  const deliveryStops = data.stops.filter((p) => !p.depot);
  const totalService = deliveryStops.every((p) =>
    Number.isFinite(p.service_seconds),
  )
    ? deliveryStops.reduce((total, p) => total + p.service_seconds, 0)
    : null;
  setKPIs([
    duration(totalDuration),
    duration(drive),
    duration(totalService),
    clockETA(complete, data.departure_time),
    num(assigned),
    num(routes.length),
  ]);
  scheduleMetrics(scheduled, data);
  renderManifest();
}
function renderRouteInfo() {
  const r = catalog?.routes.find((x) => x.id === q("route").value);
  q("route-info").textContent = r
    ? `${r.date} · ${r.departure.slice(0, 5)} · ${num(r.volume_cm3 / 1000, 1)} L`
    : "";
}
function controls() {
  q("windows-hint").textContent = q("windows").checked
    ? "On: start service in window; wait if early."
    : "Off: arrival estimates only.";
  for (const button of document.querySelectorAll("[data-source]")) {
    button.setAttribute(
      "aria-pressed",
      String(button.dataset.source === q("input-mode").value),
    );
  }
  const rawCount = Number(q("vehicles").value);
  q("fleet-minus").disabled = isSolving || rawCount <= 1;
  q("fleet-plus").disabled = isSolving || rawCount >= 6;
  const manual = q("input-mode").value === "manual",
    custom = q("input-mode").value === "custom";
  q("catalog-fields").hidden = manual || custom;
  q("custom-fields").hidden = !custom;
  q("manual-fields").hidden = !manual;
  q("draft-panel").hidden =
    !manual || (last?.status === "feasible" && !drafting);
  q("route").required = !manual && !custom;
  for (const id of ["manual-date", "manual-time"]) q(id).required = manual;
  for (const id of [
    "depot-lat",
    "depot-lng",
    "departure-date",
    "departure-time",
  ])
    q(id).required = custom;
  const count = Number(q("vehicles").value),
    fleet = count > 1;
  q("individual-toggle").hidden = !fleet;
  if (!fleet) q("individual").checked = false;
  const different = fleet && q("individual").checked;
  q("individual-fields").hidden = !different;
  if (!different) q("individual-fields").replaceChildren();
  q("capacity").disabled = different;
  if (different) renderIndividual(count);
}
function discardPlan() {
  window.DynamicDispatch?.setPlan(null);
  if (last && !window.DynamicDispatch?.isActive()) OfflineDispatch.clearPlan().catch(() => {});
  requestGeneration++;
  last = null;
  plannerRequest = null;
  plannerTrafficControls();
  q("reset-routes").hidden = true;
  q("baseline").setAttribute("aria-pressed", "false");
  showBaseline = false;
  q("kpis").hidden = true;
  q("manifest-panel").hidden = true;
  q("manifest-link").hidden = true;
  q("map-stage").textContent = "Ready to plan";
  SavedDispatches.setCurrent(null);
  manifestRows = [];
  q("download").disabled = true;
  q("download-csv").disabled = true;
  q("baseline").disabled = true;
  q("baseline").hidden = true;
  q("vehicle-cards").replaceChildren();
  q("operations-summary").replaceChildren();
  q("vehicle-filter").replaceChildren(el("option", null, "All vehicles"));
  q("vehicle-filter").options[0].value = "";
  estimatedDutyHours = null;
  costEstimate();
  q("plan-description").textContent =
    "No current optimized dispatch. Run the planner to calculate a new route.";
  setKPIs(["—", "—", "—", "—", "0", "0"]);
  renderManifest();
}
function setDraftAction(action) {
  draftAction = action;
  q("place-depot").setAttribute("aria-pressed", String(action === "depot"));
  q("place-stop").setAttribute("aria-pressed", String(action === "stop"));
}
function validPoint(lat, lng) {
  const b = catalog?.routing_bounds;
  return (
    b && lat >= b.south && lat <= b.north && lng >= b.west && lng <= b.east
  );
}
function draftPoint(lat, lng) {
  return { lat: Number(lat.toFixed(6)), lng: Number(lng.toFixed(6)) };
}
function addDraftPoint(lat, lng) {
  if (isSolving) return;
  if (!validPoint(lat, lng)) {
    notice("Choose a point inside the outlined Cairo routing area.", true);
    return;
  }
  if (draftAction === "depot" || !draftDepot) {
    draftDepot = draftPoint(lat, lng);
    setDraftAction("stop");
  } else {
    if (draftStops.length >= 100) {
      notice("Manual dispatch supports up to 100 stops.", true);
      return;
    }
    draftStops.push({
      id: "M" + String(++draftCounter).padStart(3, "0"),
      ...draftPoint(lat, lng),
      packages: 1,
      volume: 8,
      largest: 8,
      start: "",
      end: "",
    });
  }
  updateDraft();
  notice("Draft changed · optimize when ready");
}
function moveDraftPoint(id, lat, lng) {
  if (isSolving) {
    updateDraft();
    return;
  }
  if (!validPoint(lat, lng)) {
    notice("That point is outside the supported Cairo area.", true);
    updateDraft();
    return;
  }
  if (id === "DEPOT") draftDepot = draftPoint(lat, lng);
  else {
    const p = draftStops.find((s) => s.id === id);
    if (p) Object.assign(p, draftPoint(lat, lng));
  }
  updateDraft();
}
function beginDraft() {
  if (!catalog) return;
  discardPlan();
  drafting = true;
  q("draft-panel").hidden = false;
  q("map-stage").textContent = "Add delivery points";
  DispatchMap.beginDraft(catalog.routing_bounds, addDraftPoint, moveDraftPoint);
  updateDraft();
  notice("Draft mode · select the depot and delivery streets");
}
function inputField(row, key, min, step) {
  const i = el("input");
  i.type = ["start", "end"].includes(key) ? "time" : "number";
  if (i.type === "time") i.step = "60";
  else {
    i.min = String(min);
    i.step = String(step);
  }
  i.value = row[key];
  i.setAttribute("aria-label", row.id + " " + key);
  i.addEventListener("change", () => {
    row[key] = i.value;
    if (!drafting) beginDraft();
  });
  return i;
}
function updateDraft() {
  q("manual-summary").textContent =
    (draftDepot
      ? `Depot: ${draftDepot.lat.toFixed(5)}, ${draftDepot.lng.toFixed(5)}`
      : "No depot placed") + ` · ${draftStops.length} delivery stops`;
  q("draft-empty").hidden = draftStops.length > 0;
  q("draft-wrap").hidden = !draftStops.length;
  q("draft-table").replaceChildren();
  for (const row of draftStops) {
    const tr = el("tr");
    for (const val of [row.id, row.lat.toFixed(5), row.lng.toFixed(5)])
      tr.append(el("td", null, val));
    for (const [key, min, step] of [
      ["packages", 1, 1],
      ["volume", 0, 0.01],
      ["largest", 0, 0.01],
      ["start", 0, 0.1],
      ["end", 0, 0.1],
    ]) {
      const td = el("td");
      td.append(inputField(row, key, min, step));
      tr.append(td);
    }
    const td = el("td"),
      del = el("button", "secondary", "Remove");
    del.type = "button";
    del.onclick = () => {
      draftStops = draftStops.filter((p) => p.id !== row.id);
      if (!drafting) beginDraft();
      else updateDraft();
    };
    td.append(del);
    tr.append(td);
    q("draft-table").append(tr);
  }
  if (drafting) {
    DispatchMap.renderDraft(draftDepot, draftStops);
    q("map-stage").textContent = draftStops.length
      ? draftStops.length + " stops selected"
      : "Add delivery points";
    q("run").disabled =
      isSolving || !catalog?.health.ready || !draftDepot || !draftStops.length;
  }
}
function manualCSV() {
  if (!draftDepot) throw Error("Place a depot on the map first.");
  if (!draftStops.length) throw Error("Add at least one delivery stop.");
  const rows = [
    "stop_id,lat,lng,packages,volume_cm3,max_pkg_volume_cm3,tw_start_h,tw_end_h",
  ];
  for (const s of draftStops) {
    const packs = Number(s.packages),
      vol = Number(s.volume),
      large = Number(s.largest);
    if (
      !Number.isInteger(packs) ||
      packs < 1 ||
      !Number.isFinite(vol) ||
      !Number.isFinite(large) ||
      vol <= 0 ||
      large <= 0 ||
      large > vol
    )
      throw Error(
        s.id +
          ": enter valid parcels and volumes (largest parcel cannot exceed total).",
      );
    const clock = (v) => {
      const [h, m] = v.split(":").map(Number);
      return h * 60 + m;
    };
    if (
      Boolean(s.start) !== Boolean(s.end) ||
      (s.start !== "" &&
        (!Number.isFinite(clock(s.start)) ||
          !Number.isFinite(clock(s.end)) ||
          clock(s.end) <= clock(s.start)))
    )
      throw Error(
        s.id + ": enter both local window times with closing after opening.",
      );
    const departure = clock(q("manual-time").value);
    if (s.end && clock(s.end) <= departure)
      throw Error(s.id + ": delivery window closes before departure.");
    rows.push(
      [
        s.id,
        s.lat,
        s.lng,
        packs,
        vol * 1000,
        large * 1000,
        s.start ? (clock(s.start) - departure) / 60 : "",
        s.end ? (clock(s.end) - departure) / 60 : "",
      ].join(","),
    );
  }
  return rows.join("\n");
}
q("place-depot").onclick = () => {
  if (!drafting) beginDraft();
  setDraftAction("depot");
  notice("Click the new depot location on the map.");
};
q("place-stop").onclick = () => {
  if (!drafting) beginDraft();
  setDraftAction("stop");
  notice("Click delivery streets on the map.");
};
q("edit-draft").onclick = beginDraft;
q("clear-draft").onclick = () => {
  if (
    (draftDepot || draftStops.length) &&
    !confirm(window.OptiI18n.t("Clear the current unsaved delivery draft?"))
  )
    return;
  draftDepot = null;
  draftStops = [];
  draftCounter = 0;
  setDraftAction("depot");
  beginDraft();
};
function customInput() {
  if (!customCSV) return null;
  const fields = ["depot-lat", "depot-lng", "departure-date", "departure-time"];
  if (fields.some((id) => !q(id).value || !q(id).checkValidity())) return null;
  return {
    stops_csv: customCSV,
    depot_lat: Number(q("depot-lat").value),
    depot_lng: Number(q("depot-lng").value),
    departure_date: q("departure-date").value,
    departure_time: q("departure-time").value,
  };
}
async function refreshPreview() {
  if (!OfflineDispatch.online()) return;
  const mode = q("input-mode").value;
  if (mode === "manual") return;
  discardPlan();
  const ticket = requestGeneration;
  previewData = null;
  DispatchMap.endDraft();
  DispatchMap.configureCoverage(catalog?.routing_bounds, mode === "custom");
  DispatchMap.clear();
  q("map-stage").textContent = "Loading points";
  q("run").disabled = true;
  try {
    let data;
    if (mode === "catalog" && q("route").value) {
      data = await api(
        "/api/v2/dispatch/preview/" + encodeURIComponent(q("route").value),
      );
    } else if (mode === "custom" && customInput()) {
      data = await api("/api/v2/dispatch/custom-preview", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(customInput()),
      });
    } else {
      q("map-stage").textContent = "Select deliveries";
      notice("Upload a CSV and enter the depot and departure time.");
      return;
    }
    if (ticket !== requestGeneration) return;
    previewData = data;
    DispatchMap.render(data);
    const count = data.stops.filter((p) => !p.depot).length;
    q("map-stage").textContent = count + " stops selected";
    q("run").disabled = !catalog?.health.ready;
    notice(
      catalog?.health.ready
        ? "Ready to optimize."
        : "Extract the complete V2 bundle to enable optimization.",
      !catalog?.health.ready,
    );
  } catch (err) {
    if (ticket === requestGeneration) {
      q("map-stage").textContent = "Review input";
      notice(err.message, true);
    }
  }
}
// Reset only the computed dispatch. Keep the current input, vehicle count,
// constraints and any explicitly saved plans. Cancel drawing immediately.
function resetRoutes(message = "Routes reset. Optimize again when ready.") {
  if (!last || isSolving) return;
  if (q("input-mode").value === "manual") {
    beginDraft();
    notice(message);
    return;
  }
  const mode = q("input-mode").value;
  if (!previewData && mode === "custom" && !customCSV) {
    // A restored saved result is intentionally not a new import.
    // Keep its locations visible but require the original CSV before solving.
    const { route_id, input_kind, departure_date, departure_time, stops, map } =
      last;
    previewData = {
      route_id,
      input_kind,
      departure_date,
      departure_time,
      status: "preview",
      stops: stops.map(
        ({
          id,
          lat,
          lng,
          depot,
          packages,
          volume_cm3,
          has_time_window,
          tw_start_h,
          tw_end_h,
        }) => ({
          id,
          lat,
          lng,
          depot,
          packages,
          volume_cm3,
          has_time_window,
          tw_start_h,
          tw_end_h,
        }),
      ),
      routes: [],
      map: { roads: map?.roads || [], paths: [] },
    };
  }
  discardPlan();
  if (previewData) {
    DispatchMap.render(previewData);
    q("map-stage").textContent =
      previewData.stops.filter((p) => !p.depot).length + " stops selected";
    const needsCSV = mode === "custom" && !customCSV;
    q("run").disabled = !catalog?.health.ready || needsCSV;
    notice(
      needsCSV
        ? "Routes reset. Upload the original CSV to optimize again."
        : message,
    );
  } else refreshPreview();
}
q("reset-routes").onclick = () => resetRoutes();

function invalidateForFleet() {
  resetRoutes("Fleet updated. Optimize to calculate new routes.");
}
q("input-mode").onchange = () => {
  controls();
  if (q("input-mode").value === "manual") {
    if (!q("manual-date").value) {
      const date = new Date();
      q("manual-date").value =
        date.getFullYear() +
        "-" +
        String(date.getMonth() + 1).padStart(2, "0") +
        "-" +
        String(date.getDate()).padStart(2, "0");
      q("manual-time").value = "09:00";
    }
    beginDraft();
  } else {
    drafting = false;
    DispatchMap.endDraft();
    refreshPreview();
  }
};
q("csv").onchange = async () => {
  try {
    const file = q("csv").files[0];
    if (!file) {
      customCSV = null;
      refreshPreview();
      return;
    }
    if (file.size > 100000) throw Error("CSV exceeds 100 KB.");
    customCSV = await file.text();
    q("csv-info").textContent = file.name + " · ready";
    refreshPreview();
  } catch (e) {
    customCSV = null;
    notice(e.message, true);
  }
};
q("sample").onclick = async () => {
  try {
    const r = await fetch("/api/v2/template");
    if (!r.ok) throw Error("Sample unavailable.");
    customCSV = await r.text();
    q("depot-lat").value = r.headers.get("X-Depot-Lat");
    q("depot-lng").value = r.headers.get("X-Depot-Lng");
    q("departure-date").value = r.headers.get("X-Departure-Date");
    q("departure-time").value = r.headers.get("X-Departure-Time");
    q("csv-info").textContent =
      "Synthetic sample loaded · edit or upload your own CSV";
    const a = el("a", null, "Download sample");
    a.href = "/api/v2/template";
    a.download = "optimile_cairo_sample_stops.csv";
    q("csv-info").append(el("br"), a);
    refreshPreview();
  } catch (e) {
    notice(e.message, true);
  }
};
function renderIndividual(count) {
  const host = q("individual-fields");
  if (host.children.length === count) return;
  host.replaceChildren();
  for (let i = 0; i < count; i++) {
    const box = el("div", "capacity-row"),
      label = el("label", null, "Vehicle " + (i + 1) + " (L)"),
      input = el("input");
    input.type = "number";
    input.min = "1";
    input.max = "100000";
    input.step = "any";
    input.required = true;
    input.id = "vehicle-capacity-" + i;
    label.htmlFor = input.id;
    input.value = individualValues[i] ?? q("capacity").value ?? "";
    input.placeholder = "Capacity";
    input.oninput = () => {
      individualValues[i] = input.value;
      invalidateForFleet();
    };
    box.append(label, input);
    host.append(box);
  }
}
q("route").onchange = () => {
  renderRouteInfo();
  refreshPreview();
};
for (const button of document.querySelectorAll("[data-source]")) {
  button.onclick = () => {
    if (q("input-mode").value === button.dataset.source) return;
    q("input-mode").value = button.dataset.source;
    q("input-mode").dispatchEvent(new Event("change"));
  };
}
function adjustFleet(delta) {
  const count = Number(q("vehicles").value) || 1;
  q("vehicles").value = Math.min(6, Math.max(1, count + delta));
  q("vehicles").dispatchEvent(new Event("input"));
}
q("fleet-minus").onclick = () => adjustFleet(-1);
q("fleet-plus").onclick = () => adjustFleet(1);
q("vehicles").oninput = () => {
  invalidateForFleet();
  controls();
};
q("windows").onchange = () => {
  invalidateForFleet();
  controls();
};
for (const id of ["depot-lat", "depot-lng", "departure-date", "departure-time"])
  q(id).onchange = refreshPreview;
for (const id of ["manual-date", "manual-time"])
  q(id).onchange = () => {
    if (last) beginDraft();
  };
q("individual").onchange = () => {
  if (!q("individual").checked) q("individual-fields").replaceChildren();
  invalidateForFleet();
  controls();
};
q("capacity").oninput = () => {
  invalidateForFleet();
  controls();
};
q("plan-form").onsubmit = async (e) => {
  e.preventDefault();
  if (!OfflineDispatch.online()) {
    notice("Connect to the internet to optimize a new route.", true);
    return;
  }
  const ticket = ++requestGeneration;
  isSolving = true;
  plannerRequest = null;
  plannerTrafficControls();
  q("reset-routes").disabled = true;
  q("dynamic-start").disabled = true;
  q("saved-link").disabled = true;
  q("run").disabled = true;
  const disabledFields = [
    ...q("plan-form").querySelectorAll("input, select, button"),
  ].filter((field) => !field.disabled);
  disabledFields.forEach((field) => (field.disabled = true));
  const draftFields = [
    ...q("draft-table").querySelectorAll("input,button"),
    q("edit-draft"),
    q("clear-draft"),
  ];
  const enabledDraftFields = draftFields.filter((field) => !field.disabled);
  enabledDraftFields.forEach((field) => (field.disabled = true));
  q("run").textContent = "Optimizing…";
  notice("Optimizing your delivery routes…");
  q("map-stage").textContent = "Optimizing…";
  try {
    const manual = q("input-mode").value === "manual",
      custom = q("input-mode").value === "custom";
    if (custom && !customCSV)
      throw Error("Upload a CSV or load the sample first.");
    const body = {
      vehicle_count: Number(q("vehicles").value),
      capacity_cm3:
        q("individual").checked || !q("capacity").value
          ? null
          : Number(q("capacity").value) * 1000,
      enforce_windows: q("windows").checked,
    };
    if (q("individual").checked) {
      body.vehicle_capacities_cm3 = Array.from(
        q("individual-fields").querySelectorAll("input"),
      ).map((i) => Number(i.value) * 1000);
    }
    if (manual)
      Object.assign(body, {
        stops_csv: manualCSV(),
        depot_lat: draftDepot.lat,
        depot_lng: draftDepot.lng,
        departure_date: q("manual-date").value,
        departure_time: q("manual-time").value,
      });
    else if (custom)
      Object.assign(body, {
        stops_csv: customCSV,
        depot_lat: Number(q("depot-lat").value),
        depot_lng: Number(q("depot-lng").value),
        departure_date: q("departure-date").value,
        departure_time: q("departure-time").value,
      });
    else body.route_id = q("route").value;
    const endpoint = custom || manual ? "/api/v2/custom-plan" : "/api/v2/plan";
    const result = await api(endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (ticket !== requestGeneration) return;
    plannerRequest = result.status === "feasible" ? { endpoint, body } : null;
    renderPlan(result, true);
    notice(
      result.status === "feasible"
        ? custom || manual
          ? "Dispatch plan generated."
          : "Dispatch plan generated."
        : result.plan.reason || "No feasible plan found",
      result.status !== "feasible",
    );
  } catch (e) {
    if (ticket === requestGeneration) {
      notice(e.message, true);
      q("map-stage").textContent = "Review input";
    }
  } finally {
    isSolving = false;
    plannerTrafficControls();
    q("reset-routes").disabled = false;
    q("dynamic-start").disabled = false;
    q("saved-link").disabled = false;
    disabledFields.forEach((field) => (field.disabled = false));
    enabledDraftFields.forEach((field) => (field.disabled = false));
    controls();
    q("run").disabled =
      !catalog?.health.ready ||
      (q("input-mode").value === "manual" &&
        (!draftDepot || !draftStops.length));
    q("run").replaceChildren(
      document.createTextNode("Optimize routes "),
      el("span", null, "→"),
    );
  }
};
// Always use live traffic for Optimize when the server has a key. The timer
// only sends a local request for the existing input; the backend shares and
// rate-limits public-road snapshots across all plans and dispatches.
function plannerTrafficControls() {
  const button = q("planner-traffic-refresh");
  if (!button) return;
  if (window.DynamicDispatch?.isActive()) {
    button.hidden = true;
    return;
  }
  const control = last?.traffic_control;
  const live = last?.traffic?.source === "tomtom";
  const active = Boolean(
    plannerRequest && last?.status === "feasible" && control?.available,
  );
  button.hidden = !active || control?.manual_refresh_allowed === false || !OfflineDispatch.online();
  const seconds = Math.max(0, Math.ceil((plannerManualAt - Date.now()) / 1000));
  button.disabled =
    isSolving || !active || control?.quota_exhausted || seconds > 0;
  button.textContent =
    seconds > 0 && active ? "Refresh in " + seconds + "s" : "Refresh now";
  let scope = "Central Cairo · Simulation estimates · Static roads";
  if (!OfflineDispatch.online()) {
    q("map-data-scope").textContent = "Offline · saved travel estimates; live traffic paused.";
    return;
  }
  if (live) {
    scope =
      (plannerRequest ? "TomTom snapshot" : "Previous TomTom snapshot") +
      " · " +
      last.traffic.usable_samples +
      "/" +
      last.traffic.attempted +
      " probes · " +
      last.traffic.matched_edges +
      " matched directed edges · " +
      new Date(last.traffic.sampled_at).toLocaleTimeString();
    if (active && control.auto_enabled)
      scope +=
        " · Next in " +
        Math.max(0, Math.ceil((plannerDueAt - Date.now()) / 60000)) +
        " min";
  } else if (active) {
    scope = "Live traffic unavailable · Static estimates";
  }
  if (active && control.error) scope += " · Last update failed";
  if (active && control.quota_exhausted) scope += " · Refresh limit reached";
  if (q("map-data-scope").textContent !== scope &&
      q("map-data-scope").textContent !== window.OptiI18n.t(scope))
    q("map-data-scope").textContent = scope;
}
async function refreshPlannerTraffic(force = false) {
  if (
    !OfflineDispatch.online() ||
    !plannerRequest ||
    !last ||
    isSolving ||
    window.DynamicDispatch?.isActive() ||
    !last.traffic_control?.available ||
    last.traffic_control?.quota_exhausted ||
    (force
      ? Date.now() < plannerManualAt
      : !last.traffic_control.auto_enabled || Date.now() < plannerDueAt)
  )
    return;
  const request = plannerRequest,
    ticket = ++requestGeneration;
  const previous = last;
  isSolving = true;
  q("plan-form").inert = true;
  q("reset-routes").disabled = true;
  q("dynamic-start").disabled = true;
  q("saved-link").disabled = true;
  plannerTrafficControls();
  notice("Refreshing traffic and estimated routes…");
  try {
    const data = await api(request.endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        ...request.body,
        traffic_refresh: force,
        prior_sequences: Object.fromEntries(
          previous.routes.map((r) => [r.vehicle, r.sequence]),
        ),
      }),
    });
    if (ticket !== requestGeneration || window.DynamicDispatch?.isActive())
      return;
    if (data.status !== "feasible") {
      plannerDueAt = Date.now() + 600000;
      plannerManualAt = Date.now() + 60000;
      notice(
        "Traffic update could not produce a feasible plan. Previous plan retained; review before dispatch.",
        true,
      );
      return;
    }
    renderPlan(data, false, true);
    const source = data.traffic?.source === "tomtom";
    notice(
      source
        ? "Live travel estimates refreshed."
        : "Live traffic unavailable. Displaying static estimates.",
      !source,
    );
  } catch (err) {
    plannerDueAt = Date.now() + 600000;
    plannerManualAt = Date.now() + 60000;
    notice("Traffic refresh not applied · " + err.message, true);
  } finally {
    isSolving = false;
    q("plan-form").inert = false;
    q("reset-routes").disabled = false;
    q("dynamic-start").disabled = false;
    q("saved-link").disabled = false;
    plannerTrafficControls();
  }
}
q("planner-traffic-refresh").onclick = () => refreshPlannerTraffic(true);
function plannerTrafficTick() {
  if (
    !OfflineDispatch.online() ||
    window.DynamicDispatch?.isActive() ||
    q("planner").hidden ||
    document.visibilityState !== "visible"
  )
    return;
  plannerTrafficControls();
  if (Date.now() >= plannerDueAt) refreshPlannerTraffic(false);
}
setInterval(plannerTrafficTick, 1000);
document.addEventListener("visibilitychange", plannerTrafficTick);
q("download").onclick = () => {
  if (!last) return;
  const data = {
    route_id: last.route_id,
    input_kind: last.input_kind,
    status: last.status,
    stops: last.stops,
    routes: last.routes,
    plan: last.plan,
    simulated_reference_drive_seconds: last.simulated_reference_drive_seconds,
    synthetic_driver_drive_seconds: last.synthetic_driver_drive_seconds,
    scope: "Simulation-trained estimates only",
  };
  downloadFile(
    JSON.stringify(data, null, 2),
    "application/json",
    last.route_id + "-dispatch-plan.json",
  );
};
q("manifest-link").onclick = () =>
  q("manifest-panel").scrollIntoView({ behavior: "smooth" });
const navButtons = [
  document.querySelector('nav button[data-page="planner"]'),
  q("saved-link"),
  q("help-link"),
];
function showPage(page) {
  for (const [name, id, button] of [
    ["planner", "planner", navButtons[0]],
    ["saved", "saved-panel", navButtons[1]],
    ["help", "workspace-guide", navButtons[2]],
  ]) {
    q(id).hidden = name !== page;
    button.classList.toggle("active", name === page);
    if (name === page) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }
  window.scrollTo({ top: 0, behavior: "instant" });
  if (page === "planner") setTimeout(DispatchMap.resize, 50);
}
const mapPanel = document.querySelector(".map-panel");
let fauxFullscreen = false;
function fullscreenState(active) {
  q("fullscreen").setAttribute("aria-pressed", String(active));
  q("fullscreen").setAttribute(
    "aria-label",
    active ? "Exit full screen" : "Full screen",
  );
  q("fullscreen").title = active ? "Exit full screen" : "Full screen";
  q("fullscreen").innerHTML = active
    ? '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M4 9h5V4m6 0v5h5m0 6h-5v5m-6 0v-5H4"/></svg>'
    : '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M9 4H4v5m11-5h5v5m0 6v5h-5M4 15v5h5"/></svg>';
  setTimeout(() => {
    DispatchMap.resize();
    DispatchMap.fit();
  }, 90);
}
q("fullscreen").onclick = async () => {
  if (document.fullscreenElement === mapPanel) {
    await document.exitFullscreen();
    return;
  }
  if (fauxFullscreen) {
    fauxFullscreen = false;
    mapPanel.classList.remove("expanded-map");
    document.body.classList.remove("map-expanded");
    fullscreenState(false);
    return;
  }
  try {
    if (!mapPanel.requestFullscreen) throw Error("Fullscreen API unavailable");
    await mapPanel.requestFullscreen();
  } catch {
    fauxFullscreen = true;
    mapPanel.classList.add("expanded-map");
    document.body.classList.add("map-expanded");
    fullscreenState(true);
  }
};
document.addEventListener("fullscreenchange", () =>
  fullscreenState(document.fullscreenElement === mapPanel),
);
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && fauxFullscreen) q("fullscreen").click();
});

function openSavedPlan(data, saveOffline = true) {
  requestGeneration++;
  plannerRequest = null;
  previewData = null;
  showPage("planner");
  q("input-mode").value =
    data.input_kind === "simulation" ? "catalog" : "custom";
  const restoredVehicles = data.plan.vehicle_routes || [];
  q("vehicles").value = data.plan.vehicle_count || data.routes.length || 1;
  const restoredCapacities = restoredVehicles.map((v) => v.capacity_cm3 / 1000);
  const unequal =
    restoredCapacities.length > 1 && new Set(restoredCapacities).size > 1;
  q("capacity").value =
    restoredCapacities.length && !unequal ? restoredCapacities[0] : "";
  individualValues = restoredCapacities.map(String);
  q("individual").checked = unequal;
  q("individual-fields").replaceChildren();
  q("windows").checked = data.dynamic_seed?.enforce_windows ??
    (data.plan.enforce_windows === true || data.plan.capacity_only === false);
  controls();
  drafting = false;
  DispatchMap.endDraft();
  if (data.input_kind === "simulation") {
    q("route").value = data.route_id;
    renderRouteInfo();
  } else {
    customCSV = null;
    q("csv").value = "";
    q("csv-info").textContent =
      "Saved result restored. Upload a CSV or load sample to re-optimize.";
    const depot = data.stops.find((s) => s.depot);
    if (depot) {
      q("depot-lat").value = depot.lat;
      q("depot-lng").value = depot.lng;
    }
    q("departure-date").value = data.departure_date || "";
    q("departure-time").value = data.departure_time || "";
  }
  if (data.input_kind !== "simulation") DispatchMap.useOffline();
  DispatchMap.configureCoverage(
    catalog?.routing_bounds,
    data.input_kind !== "simulation",
  );
  renderPlan(data, false, false, saveOffline);
  notice(
    "Saved dispatch restored · select a new input to calculate another plan",
  );
  window.scrollTo({ top: 0, behavior: "smooth" });
}
SavedDispatches.init(openSavedPlan, notice);
q("saved-link").onclick = () => showPage("saved");
q("help-link").onclick = () => showPage("help");
navButtons[0].onclick = () => showPage("planner");
function applyConnectivity() {
  const connected = OfflineDispatch.online();
  if (!connected) DispatchMap.useOffline();
  if (window.DynamicDispatch?.isActive()) {
    window.DynamicDispatch.connectivityChanged();
    return;
  }
  q("plan-form").inert = !connected || isSolving;
  q("dynamic-start").disabled = !connected || isSolving;
  if (!connected) q("run").disabled = true;
  else if (!isSolving)
    q("run").disabled = !catalog?.health.ready ||
      (q("input-mode").value === "manual" && (!draftDepot || !draftStops.length)) ||
      (q("input-mode").value === "custom" && !customCSV);
  plannerTrafficControls();
}
let bootstrapBusy = false;
async function bootstrap() {
  if (bootstrapBusy) return;
  bootstrapBusy = true;
  let saved = null;
  try { saved = await OfflineDispatch.load(); } catch { /* unavailable storage */ }
  try {
    catalog = await api("/api/v2/dispatch/catalog");
  } catch (error) {
    catalog = saved?.catalog || null;
    if (!catalog && !saved?.plan)
      notice("Connect to the internet to plan your first dispatch.", true);
  }
  if (catalog) {
    if (catalog.public_demo)
      q("planner-subtitle").textContent = "Public demo · use fictional stops only. Do not enter customer addresses.";
    q("route").replaceChildren();
    for (const [index, route] of catalog.routes.entries()) {
      const option = el("option", null,
        `Cairo demo ${String(index + 1).padStart(2, "0")} · ${route.stops} stops`);
      option.value = route.id;
      q("route").append(option);
    }
    renderRouteInfo();
    controls();
    q("run").disabled = !catalog.health.ready;
    notice(catalog.health.ready ? "Ready to plan."
      : "Missing trained artifacts. Extract the complete V2 bundle.", !catalog.health.ready);
  }
  try {
    if (saved?.plan) {
      openSavedPlan(saved.plan, false);
      if (saved.active) window.DynamicDispatch.restore(saved);
      else notice("Saved route opened from this device. Connect to start a dispatch.");
    } else if (OfflineDispatch.online() && catalog) {
      await refreshPreview();
    }
  } catch (error) {
    notice(error.message, true);
  } finally {
    bootstrapBusy = false;
    applyConnectivity();
    OfflineDispatch.updateStatus();
  }
}
window.addEventListener("offline", applyConnectivity);
window.addEventListener("optimile-connectivity-change", applyConnectivity);
window.addEventListener("online", () => {
  if (!catalog && !window.DynamicDispatch?.isActive()) bootstrap();
  else applyConnectivity();
});
q("offline-retry").addEventListener("click", () => {
  if (window.DynamicDispatch?.isActive()) return;
  OfflineDispatch.setReachable(navigator.onLine);
  if (!catalog) bootstrap();
  else applyConnectivity();
});
bootstrap();
