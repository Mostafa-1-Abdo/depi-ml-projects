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
    ? x.toLocaleString("en-US", { maximumFractionDigits: d, minimumFractionDigits: d })
    : "—";
const duration = (s) => {
  if (!Number.isFinite(s)) return "—";
  const m = Math.round(s / 60);
  return m >= 60 ? Math.floor(m / 60) + "h " + (m % 60) + "m" : m + "m";
};
let catalog = null,
  metrics = null;
async function api(path, options = {}) {
  const response = await fetch(path, options),
    body = await response.json();
  if (!response.ok) throw Error(body.detail || "Research data unavailable");
  return body;
}
const theme = q("theme");
function setTheme(dark) {
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  theme.setAttribute("aria-pressed", String(dark));
  try {
    localStorage.setItem("optimile-theme", dark ? "dark" : "light");
  } catch (e) {}
}
theme.onclick = () => setTheme(document.documentElement.dataset.theme !== "dark");
try {
  setTheme(localStorage.getItem("optimile-theme") === "dark");
} catch (e) {
  setTheme(false);
}
function table(head, records, winner) {
  const wrap = el("div", "table-scroll"),
    t = el("table"),
    thead = el("thead"),
    hr = el("tr"),
    tb = el("tbody");
  for (const h of head) hr.append(el("th", null, h));
  thead.append(hr);
  for (const record of records) {
    const tr = el("tr");
    record.forEach((x, i) => tr.append(el("td", i === 0 && x === winner ? "winner" : null, x)));
    tb.append(tr);
  }
  t.append(thead, tb);
  wrap.append(t);
  return wrap;
}
function card(title, subtitle, wide = false) {
  const p = el("article", wide ? "panel wide" : "panel");
  p.append(el("p", "eyebrow", subtitle), el("h3", null, title));
  return p;
}
function statline(values) {
  const row = el("div", "statline");
  for (const [value, label] of values) {
    const b = el("div");
    b.append(el("strong", null, value), el("small", null, label));
    row.append(b);
  }
  return row;
}
function bars(records, winner, metric, label, format) {
  const cont = el("div", "bar-chart");
  cont.append(el("p", "eyebrow", label));
  const max = Math.max(...records.map((r) => metric(r)), 1);
  for (const r of records) {
    const row = el("div", "bar-row"),
      name = el("span", r.model === winner ? "winner" : null, r.model),
      track = el("div", "bar-track"),
      bar = el("div", r.model === winner ? "bar-fill champion" : "bar-fill");
    bar.style.width = Math.max(2, (metric(r) / max) * 100) + "%";
    track.append(bar);
    row.append(name, track, el("span", "bar-value", format(metric(r))));
    cont.append(row);
  }
  return cont;
}
async function renderModels() {
  const target = q("model-results");
  if (!metrics) {
    try {
      metrics = await api("/api/v2/metrics");
    } catch (e) {
      target.replaceChildren(el("p", null, e.message));
      return;
    }
  }
  target.replaceChildren();
  for (const [key, label] of [
    ["tier1", "Travel time prediction"],
    ["tier2", "Service time prediction"],
  ]) {
    const m = metrics[key],
      winner = m.results.find((r) => r.model === m.best_trained_model);
    const p = card(label, key.toUpperCase());
    p.append(
      statline([
        [winner.model, "VALIDATION CHAMPION"],
        [num(winner.test.mae_seconds, 2) + "s", "TEST MAE"],
        [num(winner.test.r2, 3), "TEST R²"],
      ]),
      bars(
        [...m.results]
          .filter((r) => r.kind === "trained")
          .sort((a, b) => a.val.mae_seconds - b.val.mae_seconds)
          .slice(0, 6),
        winner.model,
        (r) => r.val.mae_seconds,
        "TOP 6 VALIDATION MAE · LOWER IS BETTER",
        (v) => num(v, 2) + "s",
      ),
      table(
        ["Model", "Val MAE (s)", "Test MAE (s)", "Test R²"],
        [...m.results]
          .sort((a, b) => a.val.mae_seconds - b.val.mae_seconds)
          .map((r) => [
            r.model,
            num(r.val.mae_seconds, 2),
            num(r.test.mae_seconds, 2),
            num(r.test.r2, 3),
          ]),
        winner.model,
      ),
    );
    target.append(p);
  }
  const m = metrics.tier3,
    p = card("Optimization strategy", "TIER 3", true);
  p.append(
    statline([
      [m.strategy.selected_method.toUpperCase(), "VALIDATION CHAMPION"],
      [
        num(m.test_winner.mean_reference_saving_vs_synthetic_driver_pct, 2) + "%",
        "TEST VS SIMULATED DRIVER",
      ],
      [num(m.matrix_mean_mae_seconds.test, 2) + "s", "E2E MATRIX MAE"],
    ]),
    table(
      ["Method", "Partition", "Reference drive", "vs synthetic driver", "Runtime"],
      m.results.map((r) => [
        r.method,
        r.split,
        duration(r.mean_reference_drive_seconds),
        num(r.mean_reference_saving_vs_synthetic_driver_pct, 2) + "%",
        num(r.mean_elapsed_seconds, 3) + " s",
      ]),
      m.strategy.selected_method,
    ),
    el("p", "fine", m.limitations),
  );
  target.append(p);
}
function addSource(parent, label, link, text) {
  const div = el("div");
  div.append(el("strong", null, label));
  if (link) {
    const a = el("a", null, link);
    a.href = link;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    div.append(a, el("br"));
  }
  div.append(el("span", null, text));
  parent.append(div);
}
function renderDataset() {
  if (!catalog) return;
  const m = catalog.metadata,
    d = q("data-results");
  d.replaceChildren();
  const counts = card("Cairo synthetic dataset", "DATASET V2", true);
  counts.append(
    statline([
      [num(m.route_count), "ROUTES"],
      [num(m.stop_count), "STOPS"],
      [num(m.package_count), "PARCELS"],
      [num(m.graph_nodes), "ROAD NODES"],
    ]),
    el("p", "fine", m.scope),
  );
  d.append(counts);
  const split = card("Chronological partition", "LEAKAGE CONTROL");
  split.append(
    statline(Object.entries(m.route_split_counts).map(([k, v]) => [num(v), k.toUpperCase()])),
  );
  d.append(split);
  const refs = card("Public sources", "TRACEABILITY");
  const source = el("div", "provenance-list");
  addSource(source, "OpenStreetMap / Geofabrik", m.osm_source, m.osm_license);
  addSource(
    source,
    "Transport for Cairo",
    m.public_transport_reference?.data_source,
    `${num(m.public_transport_reference?.records)} public transit records · median ${num(m.public_transport_reference?.median_kmh, 1)} km/h · contextual reference, not courier data`,
  );
  addSource(
    source,
    "Egyptian logistics research",
    m.study_reference,
    "Contextual study; no company records supplied.",
  );
  refs.append(source);
  d.append(refs);
  const assumptions = card("Simulation assumptions", "NOT REAL ORDERS", true),
    list = el("div", "provenance-list");
  for (const [k, v] of Object.entries(m.assumptions))
    addSource(list, k.replaceAll("_", " "), null, typeof v === "string" ? v : JSON.stringify(v));
  assumptions.append(list);
  d.append(assumptions);
}
const titles = {
  models: "Model laboratory",
  dataset: "Data provenance",
  system: "System overview",
};
document.querySelectorAll("nav button[data-page]").forEach(
  (button) =>
    (button.onclick = async () => {
      const id = button.dataset.page;
      document
        .querySelectorAll("nav button[data-page]")
        .forEach((x) => x.classList.toggle("active", x === button));
      document.querySelectorAll(".page").forEach((x) => (x.hidden = x.id !== id));
      q("page-title").textContent = titles[id];
      if (id === "models") renderModels();
      if (id === "dataset") {
        try {
          if (!catalog) catalog = await api("/api/v2/catalog");
          renderDataset();
        } catch (e) {
          q("data-results").replaceChildren(el("p", null, e.message));
        }
      }
    }),
);
renderModels();
