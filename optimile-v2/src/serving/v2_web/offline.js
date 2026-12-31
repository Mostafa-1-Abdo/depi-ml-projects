/* Browser-local dispatch checkpoint and an ordered, durable completion queue.
 * No arbitrary API responses, traffic probes, or credentials are cached.
 * One active simulation per browser; conflicting tabs must reload.
 */
"use strict";
window.OfflineDispatch = (() => {
  let record = null, loaded = false, dbPromise = null, chain = Promise.resolve();
  let reachable = navigator.onLine, shellReady = false, updateAvailable = false;
  const version = 1, key = "dispatch", dbName = "optimile-offline-v1";
  const clone = (x) => JSON.parse(JSON.stringify(x));
  const q = (id) => document.getElementById(id);
  const empty = () => ({ schema: version, generation: 0, plan: null, catalog: null,
    active: null, queue: [], saved_at: null });
  function db() {
    if (!dbPromise) dbPromise = new Promise((resolve, reject) => {
      if (!window.indexedDB) return reject(Error("Offline storage is not available in this browser."));
      const request = indexedDB.open(dbName, 1);
      request.onupgradeneeded = () => request.result.createObjectStore("records");
      request.onsuccess = () => {
        const opened = request.result;
        opened.onversionchange = () => { opened.close(); dbPromise = null; };
        resolve(opened);
      };
      request.onerror = () => reject(Error("Offline storage is not available in this browser."));
    });
    return dbPromise;
  }
  async function read() {
    const opened = await db();
    return new Promise((resolve, reject) => {
      const req = opened.transaction("records", "readonly").objectStore("records").get(key);
      req.onsuccess = () => {
        const value = req.result;
        if (value && value.schema !== version) {
          reject(Error("Saved offline dispatch uses an unsupported version."));
        } else resolve(value || empty());
      };
      req.onerror = () => reject(Error("Could not read saved offline dispatch."));
    });
  }
  async function load() {
    if (loaded) return record;
    record = await read();
    loaded = true;
    return record;
  }
  function write(change) {
    // Serialize writes from this tab, and compare generations inside each
    // IndexedDB transaction to prevent stale tabs overwriting a queue.
    const next = chain.catch(() => {}).then(async () => {
      await load();
      const opened = await db();
      record = await new Promise((resolve, reject) => {
        const tx = opened.transaction("records", "readwrite");
        const store = tx.objectStore("records"), request = store.get(key);
        let updated, reason;
        request.onsuccess = () => {
          try {
            const existing = request.result || empty();
            if (existing.generation !== record.generation)
              throw Error("Another tab changed the saved dispatch. Reopen this page before continuing.");
            updated = change(clone(existing));
            updated.generation = existing.generation + 1;
            updated.saved_at = new Date().toISOString();
            store.put(updated, key);
          } catch (error) {
            reason = error;
            tx.abort();
          }
        };
        tx.oncomplete = () => resolve(updated);
        tx.onabort = tx.onerror = () => reject(reason || Error("Could not save offline progress. Check device storage."));
      });
      updateStatus();
      return record;
    });
    chain = next;
    return next;
  }
  function storePlan(plan, catalog) {
    return write((r) => {
      // A saved active dispatch cannot be replaced by a planner refresh.
      if (r.active) return r;
      r.plan = plan?.status === "feasible" ? clone(plan) : null;
      if (catalog) r.catalog = clone(catalog);
      return r;
    });
  }
  function storeActive(active, plan, catalog) {
    return write((r) => {
      if (r.active && r.active.session_id !== active.session_id)
        throw Error("A different dispatch is already saved on this device. Reopen it before starting another.");
      if (r.queue.length) throw Error("Unsynced deliveries must be reconciled before replacing this checkpoint.");
      r.plan = clone(plan || r.plan);
      r.catalog = clone(catalog || r.catalog);
      r.active = clone(active);
      return r;
    });
  }
  function commitSynced(active, expectedQueue) {
    return write((r) => {
      if (r.active?.session_id !== active.session_id ||
          JSON.stringify(r.queue) !== JSON.stringify(expectedQueue))
        throw Error("Saved progress changed during synchronization. Reopen the dispatch.");
      r.active = clone(active);
      r.queue = [];
      return r;
    });
  }
  function clearActive(sessionId) {
    return write((r) => {
      if (r.active?.session_id !== sessionId)
        throw Error("Saved progress changed during synchronization. Reopen the dispatch.");
      r.active = null;
      r.queue = [];
      return r;
    });
  }
  function clearPlan() {
    return write((r) => { if (!r.active) r.plan = null; return r; });
  }
  const sum = (xs) => xs.reduce((n, x) => n + x, 0);
  function advance(data, event) {
    const v = data.fleet.find((x) => x.vehicle === event.vehicle);
    const row = v?.schedule[0];
    if (!row || row.stop_id !== event.stop_id || row.order !== event.order)
      throw Error("The saved sequence changed. Export your offline progress before continuing.");
    const originId = v.sequence[0], stop = data.stops.find((p) => p.id === row.stop_id);
    if (!stop) throw Error("Saved route is incomplete.");
    v.schedule.shift();
    v.pending = v.schedule.length;
    v.completed += 1;
    v.ready_seconds = row.departure_seconds;
    v.available_cm3 += Math.ceil(row.volume_cm3 || 0);
    v.sequence.splice(1, 1);
    v.drive_seconds = sum(v.schedule.map((r) => r.drive_seconds));
    v.finish_seconds = v.schedule.at(-1)?.departure_seconds ?? v.ready_seconds;
    data.pending = data.pending.filter((r) => r.stop_id !== row.stop_id);
    data.completed.push(row.stop_id);
    data.history.push({ stop_id: row.stop_id, vehicle: event.vehicle,
      packages: row.packages, status: "completed", checkpoint_seconds: row.departure_seconds,
      order: row.order });
    data.stops = data.stops.map((point) => point.id === originId
      ? { ...point, lat: stop.lat, lng: stop.lng }
      : point.id === row.stop_id
        ? { id: stop.id, lat: stop.lat, lng: stop.lng, completed: true,
          vehicle: event.vehicle, packages: stop.packages, order: row.order }
        : point);
    data.routes = data.routes.flatMap((r) => r.vehicle !== event.vehicle
      ? [r] : v.pending ? [{ ...r, sequence: [...v.sequence] }] : []);
    data.map.paths = data.map.paths.flatMap((path) => {
      if (path.vehicle !== event.vehicle) return [path];
      if (!v.pending) return [];
      const first = path.stop_path_indices?.[0];
      if (!first || first.stop_id !== row.stop_id)
        throw Error("Saved route geometry does not match the next stop.");
      const cut = first.path_index;
      const tail = path.path.slice(cut);
      return tail.length > 1 ? [{ ...path, path: tail,
        stop_path_indices: path.stop_path_indices.slice(1).map((b) => ({
          ...b, path_index: b.path_index - cut })) }] : [];
    });
    data.metrics = { remaining_duration_seconds: sum(data.fleet.map((c) => c.finish_seconds - c.ready_seconds)),
      remaining_drive_seconds: sum(data.fleet.map((c) => c.drive_seconds)),
      remaining_service_seconds: sum(data.pending.map((r) => r.service_seconds)),
      finish_seconds: Math.max(...data.fleet.map((c) => c.finish_seconds)),
      pending: data.pending.length, active_vehicles: data.routes.length,
      fleet_size: data.fleet.length, traffic_delay_seconds: sum(data.pending.map((r) => r.traffic_delay_seconds)) };
    data.revision += 1;
    return data;
  }
  function projected(r = record) {
    if (!r?.active) return null;
    const data = clone(r.active);
    for (const event of r.queue) advance(data, event);
    return data;
  }
  function queueNext(vehicle, stopId, order) {
    return write((r) => {
      const event = { vehicle, stop_id: stopId, order };
      const data = projected(r);
      if (!data) throw Error("No saved active dispatch.");
      // Validate geometry and exact next stop before recording any event.
      advance(data, event);
      r.queue.push(event);
      return r;
    });
  }
  let syncBlocked = false;
  const online = () => navigator.onLine && reachable;
  function setReachable(value) {
    const changed = reachable !== value;
    reachable = value;
    updateStatus();
    if (changed) window.dispatchEvent(new Event("optimile-connectivity-change"));
  }
  function setBlocked(value) { syncBlocked = value; updateStatus(); }
  function updateStatus() {
    const banner = q("offline-status");
    if (!banner) return;
    const count = record?.queue.length || 0, active = Boolean(record?.active);
    const state = !online() ? "offline" : syncBlocked ? "blocked" : count ? "pending" : "online";
    banner.dataset.connection = state;
    const label = state === "offline" ? "Offline · saved route only. No new optimization or live traffic."
      : state === "blocked" ? "Synchronization needs attention. Local progress is preserved."
      : state === "pending" ? "Connecting · saved deliveries are waiting to synchronize."
      : shellReady ? "Online · offline map ready on this device."
      : "Online · preparing offline map…";
    q("offline-message").textContent = updateAvailable && state === "online"
      ? "New app version ready. Reopen the app when convenient." : label;
    q("offline-count").textContent = count ? count + " unsynced completions" : "";
    q("offline-export").hidden = !active;
    q("offline-retry").hidden = !active && online();
    q("offline-retry").disabled = !navigator.onLine;
    q("street-map").disabled = !online();
    if (!online()) window.DispatchMap?.useOffline();
  }
  async function prepareShell() {
    if (!("serviceWorker" in navigator) || !("caches" in window)) return;
    try {
      await navigator.serviceWorker.register("/sw.js");
      const registration = await navigator.serviceWorker.ready;
      // The worker precaches this named local map; OSM street tiles are never copied.
      shellReady = Boolean(await caches.match("/api/v2/basemap") && await caches.match("/"));
      if (!shellReady && navigator.onLine) {
        registration.active?.postMessage({ kind: "prepare-offline" });
      }
    } catch { /* normal online experience remains available */ }
    updateStatus();
  }
  let hadController = Boolean(navigator.serviceWorker?.controller);
  navigator.serviceWorker?.addEventListener("controllerchange", () => {
    if (hadController) updateAvailable = true;
    hadController = true;
    updateStatus();
  });
  navigator.serviceWorker?.addEventListener("message", (event) => {
    if (event.data?.kind === "offline-prepared") {
      shellReady = Boolean(event.data.ready);
      updateStatus();
    }
  });
  let installPrompt = null, installedInBrowser = false;
  const standalone = window.matchMedia("(display-mode: standalone)");
  function installVisibility() {
    q("install-app").hidden = installedInBrowser || standalone.matches || navigator.standalone === true;
    q("install-app").setAttribute("aria-haspopup", installPrompt ? "false" : "dialog");
  }
  function showInstallGuide() {
    const dialog = q("install-dialog");
    if (!dialog.open) dialog.showModal();
  }
  installVisibility();
  standalone.addEventListener?.("change", installVisibility);
  window.addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault();
    installPrompt = event;
    installVisibility();
  });
  window.addEventListener("appinstalled", () => {
    installedInBrowser = true;
    installPrompt = null;
    installVisibility();
  });
  q("install-app").onclick = async () => {
    if (!installPrompt) {
      showInstallGuide();
      return;
    }
    const prompt = installPrompt;
    installPrompt = null;
    installVisibility();
    try {
      await prompt.prompt();
      const choice = await prompt.userChoice;
      if (choice?.outcome === "accepted") navigator.storage?.persist?.().catch(() => {});
      // A dismissed prompt is consumed; keep the install control visible
      // with manual instructions. Hide only when installation is confirmed.
    } catch {
      showInstallGuide();
    }
  };
  q("install-close").onclick = () => q("install-dialog").close();
  q("offline-export").onclick = async () => {
    try {
      const r = await load(), data = projected(r);
      if (!data) return;
      // The recovery credential is for this browser only, never export it.
      delete data.checkpoint;
      delete data.session_id;
      const payload = { scope: "Browser-local simulation progress; not proof of delivery",
        saved_at: r.saved_at, unsynced_completions: r.queue, dispatch: data };
      const url = URL.createObjectURL(new Blob([JSON.stringify(payload, null, 2)], {type: "application/json"}));
      const a = document.createElement("a");
      a.href = url; a.download = "optimile-offline-progress.json"; a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) { window.alert(window.OptiI18n?.t(e.message) ?? e.message); }
  };
  window.addEventListener("offline", () => setReachable(false));
  window.addEventListener("online", () => { setReachable(true); prepareShell(); });
  prepareShell();
  return { load, read, flush: () => chain.catch(() => {}), storePlan, storeActive, commitSynced,
    clearActive, clearPlan, queueNext, projected, get: () => record, online, setReachable,
    setBlocked, updateStatus, get ready() { return shellReady; }, get blocked() {return syncBlocked;} };
})();
