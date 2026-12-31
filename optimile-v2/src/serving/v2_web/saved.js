/* Explicit, browser-local saved dispatches. Nothing is sent to the server. */
"use strict";
window.SavedDispatches = (() => {
  const key = "optimile-saved-dispatches-v1",
    limit = 24;
  const q = (id) => document.getElementById(id),
    el = (tag, cls, text) => {
      const n = document.createElement(tag);
      if (cls) n.className = cls;
      if (text !== undefined) n.textContent = text;
      return n;
    };
  let current = null,
    onOpen,
    onNotice;
  function read() {
    try {
      const list = JSON.parse(localStorage.getItem(key) || "[]");
      return Array.isArray(list)
        ? list.filter(
            (x) =>
              x &&
              typeof x.id === "string" &&
              typeof x.label === "string" &&
              x.payload?.status === "feasible" &&
              Array.isArray(x.payload?.stops) &&
              Array.isArray(x.payload?.routes),
          )
        : [];
    } catch (e) {
      return [];
    }
  }
  function write(list) {
    const raw = JSON.stringify(list);
    if (list.length > limit || raw.length > 1400000)
      throw Error("Local storage limit reached. Remove an older saved dispatch.");
    localStorage.setItem(key, raw);
    render();
  }
  function time(s) {
    if (!Number.isFinite(s)) return "—";
    const m = Math.round(s / 60);
    return m >= 60 ? `${Math.floor(m / 60)}h ${m % 60}m` : `${m}m`;
  }
  function snapshot(data) {
    // Basemap geometry is already bundled; store only route geometry, not the
    // thousands of background road segments. No model or policy metadata.
    return {
      route_id: data.route_id,
      input_kind: data.input_kind,
      status: data.status,
      departure_date: data.departure_date,
      departure_time: data.departure_time,
      departure_timezone: data.departure_timezone,
      stops: data.stops,
      routes: data.routes,
      plan: data.plan,
      simulated_reference_drive_seconds: data.simulated_reference_drive_seconds,
      synthetic_driver_drive_seconds: data.synthetic_driver_drive_seconds,
      map: data.map
        ? {
            paths: data.map.paths || [],
            roads: [],
            bounds: data.map.bounds,
            baseline: data.map.baseline,
          }
        : null,
      scope: "Local simulation-trained estimate; not actual operation data",
    };
  }
  function render() {
    const list = read(),
      host = q("saved-results");
    q("saved-count").textContent = list.length;
    host.replaceChildren();
    if (!list.length) {
      host.append(
        el(
          "div",
          "saved-empty",
          "No saved dispatches yet. Optimize a route and select Save dispatch.",
        ),
      );
      return;
    }
    for (const item of list) {
      const d = item.payload,
        card = el("article", "saved-card"),
        header = el("div", "saved-head"),
        icon = el("span", "saved-icon", "▣");
      header.append(icon, el("div", "saved-title", item.label));
      card.append(header);
      card.append(
        el(
          "p",
          "fine",
          `${d.departure_date || "—"} · ${d.departure_time?.slice(0, 5) || "—"} · ${d.input_kind === "simulation" ? "Demo" : "Local input"}`,
        ),
      );
      const info = el("div", "saved-stats");
      for (const [value, label] of [
        [String(d.stops.filter((p) => !p.depot).length), "Stops"],
        [String(d.routes.length), "Vehicles"],
        [time(d.plan.total_drive_seconds ?? d.plan.drive_seconds ?? d.plan.schedule?.drive_seconds), "Drive"],
      ]) {
        const block = el("div");
        block.append(el("strong", null, value), el("small", null, label));
        info.append(block);
      }
      card.append(info);
      const buttons = el("div", "map-buttons"),
        open = el("button", "secondary", "Open plan"),
        remove = el("button", "secondary", "Delete");
      open.type = "button";
      remove.type = "button";
      open.onclick = () => onOpen(structuredClone(item.payload));
      remove.onclick = () => {
        if (confirm(window.OptiI18n.t(`Delete "${item.label}" from this browser?`))) {
          try {
            write(read().filter((x) => x.id !== item.id));
            onNotice("Saved dispatch removed.");
          } catch (e) {
            onNotice(e.message, true);
          }
        }
      };
      buttons.append(open, remove);
      card.append(buttons);
      host.append(card);
    }
  }
  function setCurrent(data) {
    current = data;
    q("save-current").disabled = !data;
  }
  function init(open, notice) {
    onOpen = open;
    onNotice = notice;
    render();
    q("saved-link").onclick = () => q("saved-panel").scrollIntoView({ behavior: "smooth" });
    q("save-current").onclick = () => {
      if (!current) return;
      q("save-name").value =
        (current.input_kind === "simulation" ? "Demo " : "Dispatch ") +
        current.route_id +
        " · " +
        (current.departure_date || "");
      q("save-dialog").showModal();
      q("save-name").select();
    };
    q("save-cancel").onclick = () => q("save-dialog").close();
    q("save-form").onsubmit = (e) => {
      e.preventDefault();
      if (!current) return;
      const name = q("save-name").value.trim();
      if (!name) return;
      try {
        write([
          {
            id: crypto.randomUUID(),
            label: name,
            saved_at: new Date().toISOString(),
            payload: snapshot(current),
          },
          ...read(),
        ]);
        q("save-dialog").close();
        onNotice("Dispatch saved in this browser.");
      } catch (error) {
        onNotice(error.message, true);
        q("save-dialog").close();
      }
    };
  }
  return { init, setCurrent };
})();
