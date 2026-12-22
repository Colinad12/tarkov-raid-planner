"use strict";

// Kleiner DOM-Helfer. Texte aus den Spieldaten landen immer über textContent/createTextNode in der Seite.
function h(tag, attrs, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (key === "class") el.className = value;
    else if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else if (value === true) el.setAttribute(key, "");
    else if (value !== false && value != null) el.setAttribute(key, value);
  }
  for (const child of children.flat()) {
    if (child == null || child === false) continue;
    el.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return el;
}
const $ = (id) => document.getElementById(id);

async function api(path, body) {
  const options = body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json", "X-Planner": "1" }, body: JSON.stringify(body),
  };
  const response = await fetch(path, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || "Fehler " + response.status);
  return data;
}

// Merkt sich Kleinigkeiten pro Browser (Auswahl, abgehakte Packliste). Fehlt der Speicher, läuft alles trotzdem.
const store = {
  get(key, fallback) { try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch { return fallback; } },
  set(key, value) { try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* privater Modus o. ä. */ } },
};

const SECTION_TITLES = {
  keys: "Schlüssel", bring: "Mitbringen", find: "Im Raid finden",
  handin: "Besorgen & abgeben (kein Raid nötig)", notes: "Waffen & Ausrüstung",
};
const HIDDEN_LABELS = {
  locked: "Vorgänger fehlen", done: "erledigt", level: "Level zu niedrig", blocked: "durch andere Quest blockiert",
  other_faction: "andere Fraktion", failed: "fehlgeschlagen",
};

const app = {
  state: null, maps: [], mapKey: null, view: null, selected: new Set(), plan: null, openPreds: new Set(), busy: false,
  route: null, order: null, spawn: null, extract: null, zoom: { z: 1, x: 0, y: 0 },
  mode: "plan", // "plan" = Planung, "route" = Routen-Modus mit großer Karte
  onTick: null, // wird im Routen-Modus bei jedem Häkchen aufgerufen (Fortschrittsbalken)
};
const PALETTE = ["#e6b422", "#4fb3ff", "#ff6b6b", "#7ddc7d", "#c58bff", "#ff9f43", "#3dd6d0", "#f78fb3"];

// --- Start --------------------------------------------------------------------------------------------------

async function init() {
  $("btn-refresh").addEventListener("click", () => app.mapKey && loadMap(app.mapKey));
  $("btn-update").addEventListener("click", updateData);
  $("btn-settings").addEventListener("click", () => openSetup(false));
  $("setup-cancel").addEventListener("click", () => $("setup").close());
  $("setup-form").addEventListener("submit", saveSetup);
  $("f-logdir").addEventListener("change", checkLogDir);
  await refreshState();
  if (!app.state.configured) openSetup(true);
  await loadMaps();
  const wanted = (location.hash.match(/^#map=([\w-]+)$/) || [])[1] || store.get("lastMap", null);
  if (wanted && app.maps.some((m) => m.key === wanted)) await loadMap(wanted);
}

async function refreshState() {
  app.state = await api("/api/state");
  const cfg = app.state.config;
  $("player").textContent = app.state.configured ? `${cfg.faction} · Level ${cfg.pmc_level} · ${cfg.mode.toUpperCase()}` : "";
  renderBanner();
}

function renderBanner() {
  const banner = $("banner");
  banner.replaceChildren();
  const { has_data, data, config } = app.state;
  if (!has_data) {
    banner.append(h("span", {}, "Es sind noch keine Spieldaten vorhanden. Sie werden einmalig von tarkov.dev geladen (ca. 1 MB, danach läuft alles offline)."),
      h("button", { class: "primary", onclick: updateData }, "Jetzt herunterladen"));
    banner.hidden = false;
  } else if (data.mode !== config.mode) {
    banner.append(h("span", {}, `Die Spieldaten sind für ${data.mode.toUpperCase()}, du spielst ${config.mode.toUpperCase()}.`),
      h("button", { class: "primary", onclick: updateData }, "Daten aktualisieren"));
    banner.hidden = false;
  } else {
    banner.hidden = true;
  }
}

async function loadMaps() {
  app.maps = app.state.has_data ? await api("/api/maps") : [];
  const list = $("maps");
  list.replaceChildren(...app.maps.map((map) => h("li", {},
    h("button", { "data-key": map.key, onclick: () => loadMap(map.key) }, map.name))));
  if (app.mapKey) markCurrentMap();
}

function markCurrentMap() {
  for (const button of document.querySelectorAll("#maps button")) {
    button.setAttribute("aria-current", String(button.dataset.key === app.mapKey));
  }
}

// --- Karte laden (gleicht vorher das Log ab) -----------------------------------------------------------------

async function loadMap(key) {
  app.mapKey = key;
  store.set("lastMap", key);
  markCurrentMap();
  $("quests").replaceChildren(h("p", { class: "muted" }, "Gleiche mit dem Missions-Log ab …"));
  try {
    app.view = await api("/api/map/" + encodeURIComponent(key));
  } catch (error) {
    $("quests").replaceChildren(h("p", { class: "error" }, error.message));
    return;
  }
  const log = app.view.log;
  $("log-stand").textContent = log.found ? `Log-Stand: ${log.stand_text || "–"} (${log.ms} ms)` : "Log-Stand: kein Logordner gefunden";
  const known = new Set([...app.view.active, ...app.view.available, ...app.view.anywhere_active, ...app.view.anywhere_available].map((q) => q.id));
  app.selected = new Set(store.get("sel:" + key, []).filter((id) => known.has(id)));
  const saved = store.get("route:" + key, {});
  app.spawn = saved.spawn || null;
  app.extract = saved.extract ?? null; // "" heißt bewusst kein Extract, null heißt noch nicht gewählt
  renderQuests();
  await refreshRight();
}

// Karte/Route und Items neu laden. Eine neue Auswahl verwirft die manuelle Reihenfolge.
async function refreshRight() {
  app.order = null;
  await Promise.all([loadPlan(), loadRoute()]);
}

// --- Missionsliste ------------------------------------------------------------------------------------------

function renderQuests() {
  const view = app.view;
  $("quests-title").textContent = "Missionen · " + view.map.name;
  const root = $("quests");
  // Leiste oben in der Liste: bleibt beim Scrollen sichtbar und startet die Route
  const nodes = [h("div", { class: "selbar" },
    h("span", { class: app.selected.size ? "" : "muted" }, app.selected.size ? `${app.selected.size} Mission(en) gewählt` : "Noch nichts gewählt"),
    h("button", { class: "primary", disabled: !app.selected.size, onclick: startRoute, title: "Große Karte mit Route öffnen" }, "Route starten ▶"))];
  if (!view.level_known) nodes.push(h("p", { class: "muted small" }, "PMC-Level unbekannt, der Level-Filter ist aus (Einstellungen)."));

  const safeActive = view.active.filter(isSafeActive);
  nodes.push(sectionHead(`Aktiv angenommen (${view.active.length})`,
    h("button", { class: "small", disabled: safeActive.length === 0, title: "Wählt alle sicher aktiven Missionen (aus Log oder manuell), ohne „Ziel erfüllt“ und ohne abgeleitete",
      onclick: () => { safeActive.forEach((q) => app.selected.add(q.id)); selectionChanged(); } }, "Alle aktiven wählen")));
  nodes.push(...questList(view.active, "Keine aktiven Missionen auf dieser Karte."));

  nodes.push(sectionHead(`Wäre verfügbar (${view.available.length})`));
  nodes.push(h("p", { class: "muted small" }, "Berechnet aus Vorgängern und Level. Das Log kennt keine älteren Quests, die Liste ist ein Vorschlag."));
  nodes.push(...questList(view.available, "Nichts verfügbar."));

  const anywhere = view.anywhere_active.length + view.anywhere_available.length;
  if (anywhere) {
    nodes.push(h("details", { class: "group" }, h("summary", {}, `Ohne feste Karte (${anywhere})`),
      ...questList([...view.anywhere_active, ...view.anywhere_available], "")));
  }
  const hidden = Object.entries(view.hidden).filter(([, n]) => n > 0);
  if (hidden.length) nodes.push(h("p", { class: "hidden-note" }, "Ausgeblendet: " + hidden.map(([k, n]) => `${n}× ${HIDDEN_LABELS[k] || k}`).join(", ")));
  if (view.unknown_quests.length) nodes.push(h("p", { class: "hidden-note" }, `${view.unknown_quests.length} Quest(s) aus dem Log sind in den Spieldaten unbekannt (z. B. brandneu). Sie werden nicht angezeigt.`));
  root.replaceChildren(...nodes);
}

function isSafeActive(q) { return (q.source === "log" || q.source === "override") && !q.ready; }
function sectionHead(title, ...extra) { return h("div", { class: "section-head" }, h("h3", {}, title), ...extra); }
function questList(quests, emptyText) {
  return quests.length ? quests.map(questCard) : (emptyText ? [h("p", { class: "muted small" }, emptyText)] : []);
}

function questCard(q) {
  const badges = [];
  if (q.ready) badges.push(h("span", { class: "badge ready" }, "Ziel erfüllt"));
  if (q.source === "override") badges.push(h("span", { class: "badge manual" }, "manuell"));
  if (q.source === "inferred") badges.push(h("span", { class: "badge guess", title: "Aus einer Folgequest abgeleitet" }, "vermutlich angenommen"));
  if (q.trader_hint) badges.push(h("span", { class: "badge", title: "Händlerstufe nötig, wird nicht geprüft" }, "Händlerstufe"));

  const checkbox = h("input", { type: "checkbox", "aria-label": q.name, checked: app.selected.has(q.id),
    onchange: (e) => { e.target.checked ? app.selected.add(q.id) : app.selected.delete(q.id); selectionChanged(); } });
  const actions = h("div", { class: "quest-actions", hidden: true },
    actionButton("Erledigt", q, "done"), actionButton("Aktiv", q, "active"), actionButton("Ziel erfüllt", q, "ready"),
    q.override ? actionButton("Zurücksetzen (Log gilt)", q, "clear") : null,
    q.has_preds ? h("button", { class: "small", onclick: () => togglePreds(q.id) }, "Vorgänger anzeigen") : null,
    q.wiki ? h("a", { href: q.wiki, target: "_blank", rel: "noopener noreferrer" }, "Wiki") : null);
  const preds = h("div", { class: "preds", id: "preds-" + q.id, hidden: !app.openPreds.has(q.id) });
  if (app.openPreds.has(q.id)) fillPreds(q.id, preds);

  return h("div", { class: "quest" },
    h("div", { class: "quest-row" }, checkbox,
      h("span", { class: "quest-name" }, h("span", { class: "title" }, q.name),
        h("span", { class: "meta" }, q.level > 0 ? `${q.trader} · Lvl ${q.level}` : q.trader)),
      badges, h("button", { class: "small ghost", "aria-label": "Aktionen", onclick: () => { actions.hidden = !actions.hidden; } }, "⋯")),
    actions, preds);
}

function actionButton(label, q, state) {
  return h("button", { class: "small", onclick: async () => { await api("/api/override", { quest: q.id, state }); await loadMap(app.mapKey); } }, label);
}

// --- Vorgänger (nur auf Wunsch) -----------------------------------------------------------------------------

async function togglePreds(id) {
  const box = $("preds-" + id);
  if (app.openPreds.has(id)) { app.openPreds.delete(id); box.hidden = true; return; }
  app.openPreds.add(id);
  box.hidden = false;
  await fillPreds(id, box);
}

async function fillPreds(id, box) {
  box.replaceChildren(h("span", { class: "muted" }, "Lade Vorgänger …"));
  const data = await api(`/api/quest/${encodeURIComponent(id)}/predecessors`);
  const stateText = (p) => ({ active: "angenommen", done: "erledigt", failed: "fehlgeschlagen", available: "verfügbar", locked: "gesperrt" }[p.category] || p.category);
  box.replaceChildren(
    h("strong", {}, `Vorgänger (${data.predecessors.length})`),
    h("ul", {}, data.predecessors.map((p) => h("li", {}, `${p.name} – ${stateText(p)}${p.source === "inferred" ? " (abgeleitet)" : p.source === "override" ? " (manuell)" : ""}`))),
    h("div", { class: "quest-actions" },
      h("button", { class: "small", onclick: async () => { await api("/api/predecessors/mark", { quest: id }); await loadMap(app.mapKey); } }, "Alle Vorgänger als erledigt markieren"),
      data.bulk_marked ? h("button", { class: "small", onclick: async () => { await api("/api/predecessors/unmark", { quest: id }); await loadMap(app.mapKey); } }, `Diese Markierungen zurücknehmen (${data.bulk_marked})`) : null));
}

// --- Planung rechts -----------------------------------------------------------------------------------------

function selectionChanged() {
  store.set("sel:" + app.mapKey, [...app.selected]);
  renderQuests();
  refreshRight();
}

async function loadPlan() {
  const box = $("result");
  if (!app.selected.size) {
    app.plan = null;
    box.replaceChildren(h("p", { class: "muted" }, "Hake Missionen an, dann erscheinen hier Karte, Route, Items und Packliste."));
    return;
  }
  try {
    app.plan = await api("/api/plan", { map: app.mapKey, quests: [...app.selected] });
  } catch (error) {
    box.replaceChildren(h("p", { class: "error" }, error.message));
    return;
  }
  renderPlan();
}

function needLine(need) {
  const label = need.alts.length
    ? h("details", {}, h("summary", {}, need.label), h("ul", {}, need.alts.map((name) => h("li", {}, name))))
    : need.label;
  return h("div", { class: "need" }, need.count > 1 ? h("span", { class: "count" }, need.count + "× ") : null, label,
    need.fir ? h("span", { class: "fir" }, "FiR") : null, need.optional ? h("span", { class: "muted" }, " (optional)") : null);
}

function renderPlan() {
  const plan = app.plan;
  const packChecked = loadTicks("pack");
  const nodes = [];
  if (plan.access.length) {
    nodes.push(h("div", { class: "card" }, h("h3", {}, "Kartenzugang"), plan.access.map(needLine)));
  }
  for (const quest of plan.quests) {
    const card = h("div", { class: "card" }, h("h3", {}, quest.name));
    let any = false;
    for (const [section, title] of Object.entries(SECTION_TITLES)) {
      const needs = quest.needs[section];
      if (!needs.length) continue;
      any = true;
      card.append(h("div", { class: "need-title" }, title));
      card.append(...needs.map((n) => section === "notes" && n.text ? h("div", { class: "need" }, n.text) : needLine(n)));
    }
    if (!any) card.append(h("p", { class: "muted small" }, "Keine Items nötig."));
    card.append(h("details", {}, h("summary", { class: "muted small" }, "Ziele"),
      h("ul", { class: "objectives" }, quest.objectives.map((o) =>
        h("li", { class: o.here ? "" : "elsewhere", title: o.here ? "" : "Anderer Ort" }, o.text + (o.optional ? " (optional)" : ""))))));
    nodes.push(card);
  }
  const rows = plan.packing.map((row) => {
    const done = packChecked.has(row.key);
    const label = row.alts.length ? h("details", {}, h("summary", {}, row.label), h("ul", {}, row.alts.map((n) => h("li", {}, n)))) : row.label;
    return h("li", {}, h("label", {},
      h("input", { type: "checkbox", checked: done, onchange: (e) => {
        e.target.checked ? packChecked.add(row.key) : packChecked.delete(row.key);
        saveTicks("pack", packChecked);
        e.target.closest("li").querySelector(".what").classList.toggle("done", e.target.checked);
      } }),
      h("span", { class: "what" + (done ? " done" : "") },
        h("span", { class: "count" }, `${row.count}× `), label, row.fir ? h("span", { class: "fir" }, "FiR") : null,
        h("span", { class: "for" }, `${SECTION_TITLES[row.section].split(" (")[0]} · ${row.quests.join(", ")}`))));
  });
  nodes.push(h("div", { class: "card" }, h("h3", {}, "Packliste"),
    rows.length ? h("ul", { class: "pack" }, rows) : h("p", { class: "muted small" }, "Für diese Auswahl muss nichts mitgenommen werden.")));
  $("result").replaceChildren(...nodes);
}

// --- Karte & Route ------------------------------------------------------------------------------------------

function routeBody() {
  return { map: app.mapKey, quests: [...app.selected], spawn: app.spawn, extract: app.extract, order: app.order };
}

async function loadRoute() {
  const box = $("route");
  if (!app.selected.size) {
    app.route = null;
    box.replaceChildren();
    if (app.mode === "route") stopRoute();
    return;
  }
  try {
    app.route = await api("/api/route", routeBody());
  } catch (error) {
    box.replaceChildren(h("p", { class: "error" }, error.message));
    return;
  }
  renderRoute();
}

function routeSettingsChanged() {
  store.set("route:" + app.mapKey, { spawn: app.spawn, extract: app.extract });
  app.order = null; // neuer Start oder Ausgang: Reihenfolge wird neu berechnet
  loadRoute();
}

// Abgehakte Stops und Packliste gelten nur für den aktuellen Log-Stand: Nach einer neuen Runde beginnen sie leer.
function loadTicks(kind) {
  const saved = store.get(`${kind}:${app.mapKey}`, {});
  return new Set(saved.stand === app.view.log.stand ? saved.keys : []);
}
function saveTicks(kind, checked) {
  store.set(`${kind}:${app.mapKey}`, { stand: app.view.log.stand, keys: [...checked] });
}

function pin(point, cls, text, title, color, stopId) {
  return h("span", {
    class: `pin ${cls}${point.outside ? " outside" : ""}`, title, "data-stop": stopId,
    style: `left:${point.u * 100}%;top:${point.v * 100}%` + (color ? `;background:${color}` : ""),
  }, text);
}

function linesOverlay(path) {
  if (path.length < 2) return null;
  const holder = document.createElement("div");
  // Nur Zahlen aus dem Server, daher unkritisch.
  const points = path.map((p) => `${Number(p.u).toFixed(4)},${Number(p.v).toFixed(4)}`).join(" ");
  holder.innerHTML = `<svg class="lines" viewBox="0 0 1 1" preserveAspectRatio="none"><polyline class="shadow" points="${points}"/><polyline points="${points}"/></svg>`;
  return holder.firstChild;
}

// Bausteine der Routenansicht. Sie werden in der Planung (kleine Vorschau) und im Routen-Modus (groß) benutzt.
function routeParts(r, large) {
  const spawn = r.spawn_areas.find((a) => a.key === r.spawn);
  const extract = r.extracts.find((x) => x.id === r.extract);

  const spawnSelect = h("select", { onchange: (e) => { app.spawn = e.target.value || null; routeSettingsChanged(); } },
    h("option", { value: "" }, "automatisch"),
    r.spawn_areas.map((a) => h("option", { value: a.key, selected: a.key === r.spawn }, `${a.label} (${a.count} Spawns)`)));
  const extractSelect = h("select", { onchange: (e) => { app.extract = e.target.value; routeSettingsChanged(); } },
    h("option", { value: "" }, "keiner gewählt"),
    r.extracts.map((x) => h("option", { value: x.id, selected: x.id === r.extract }, x.label + (x.warn ? " ⚠" : ""))));
  const controls = h("div", { class: "route-controls" },
    h("label", {}, "Spawn-Gegend", spawnSelect), h("label", {}, "Extract", extractSelect),
    app.order ? h("button", { class: "small", onclick: () => { app.order = null; loadRoute(); } }, "Reihenfolge neu berechnen") : null);

  const pins = [];
  if (spawn) pins.push(pin(spawn, "spawn", "S", "Spawn: " + spawn.label));
  for (const stop of r.stops) {
    stop.points.forEach((p, i) => pins.push(pin(p, i === 0 ? "" : "alt", i === 0 ? stop.n : "", stop.text, PALETTE[stop.color], stop.id)));
  }
  if (extract) {
    pins.push(pin(extract, "extract", "E", "Extract: " + extract.label));
    extract.switch_points.forEach((p) => pins.push(pin(p, "switch", "", "Schalter: " + p.name)));
  }
  const path = [spawn, ...r.stops.map((s) => s.visit), extract].filter(Boolean);
  const mapBox = h("div", { class: "mapbox", style: `aspect-ratio:${r.geo.aspect}` },
    r.geo.image ? h("img", { src: r.geo.image, alt: "Karte" }) : h("div", { class: "grid" }), linesOverlay(path), pins);
  const view = h("div", { class: "mapview", style: `--aspect:${r.geo.aspect}` }, mapBox, h("div", { class: "map-tools" },
    h("button", { class: "small", title: "Vergrößern", onclick: () => zoomBy(mapBox, view, 1.5) }, "+"),
    h("button", { class: "small", title: "Verkleinern", onclick: () => zoomBy(mapBox, view, 1 / 1.5) }, "−"),
    h("button", { class: "small", title: "Ansicht zurücksetzen", onclick: () => { app.zoom = { z: 1, x: 0, y: 0 }; applyZoom(mapBox, view); } }, "⟲")));
  enableMapGestures(mapBox, view);
  view.refit = () => applyZoom(mapBox, view); // nach dem Einhängen aufrufen, erst dann hat die Karte eine Größe

  const info = h("div", { class: "extract-info" });
  if (extract) {
    info.append(h("strong", {}, "Extract: " + extract.label),
      extract.required_by.length ? h("div", { class: "muted small" }, "Verlangt von: " + extract.required_by.join(", ")) : null,
      h("ul", {}, (extract.conditions.length ? extract.conditions
        : ["Keine besondere Bedingung in den Daten (Flare-Bedingungen sind dort nicht erfasst)"]).map((c) => h("li", {}, c))));
  } else {
    info.append(h("span", { class: "muted" }, "Wähle einen Extract, dann erscheinen hier seine Bedingungen."));
  }

  // Stops und Ziele ohne Ort, jeweils mit Häkchen (gelten bis zum nächsten Log-Eintrag)
  const done = loadTicks("stops");
  const tickBox = (id) => h("input", { type: "checkbox", "aria-label": "Erledigt", checked: done.has(id), onchange: (e) => {
    e.target.checked ? done.add(id) : done.delete(id);
    saveTicks("stops", done);
    e.target.closest("li").classList.toggle("done", e.target.checked);
    if (app.onTick) app.onTick(done);
  } });
  const dropStop = (event, targetId) => {
    event.preventDefault();
    const ids = r.stops.map((s) => s.id).filter((id) => id !== app.dragId);
    const rect = event.currentTarget.getBoundingClientRect();
    const after = event.clientY > rect.top + rect.height / 2;
    ids.splice(ids.indexOf(targetId) + (after ? 1 : 0), 0, app.dragId);
    app.order = ids;
    loadRoute();
  };
  const focusStop = (stop) => { // im Routen-Modus: auf den Stop zoomen
    const vw = view.clientWidth, vh = view.clientHeight;
    app.zoom = { z: 3, x: vw / 2 - stop.visit.u * vw * 3, y: vh / 2 - stop.visit.v * vh * 3 };
    applyZoom(mapBox, view);
  };
  const list = h("ul", { class: "stops" }, r.stops.map((stop) => h("li", {
    draggable: "true", "data-id": stop.id, class: done.has(stop.id) ? "done" : "",
    ondragstart: (e) => { app.dragId = stop.id; e.dataTransfer.setData("text/plain", stop.id); e.dataTransfer.effectAllowed = "move"; },
    ondragover: (e) => { e.preventDefault(); e.currentTarget.classList.add("dragover"); },
    ondragleave: (e) => e.currentTarget.classList.remove("dragover"),
    ondrop: (e) => dropStop(e, stop.id),
    onmouseenter: () => highlight(stop.id, true), onmouseleave: () => highlight(stop.id, false),
  },
  h("span", { class: "handle", title: "Ziehen zum Umsortieren" }, "⋮⋮"),
  h("span", { class: "num", style: `background:${PALETTE[stop.color]}`, title: large ? "Auf der Karte zeigen" : "",
    onclick: large ? () => focusStop(stop) : null }, stop.n),
  h("label", { class: "txt" }, stop.text + (stop.optional ? " (optional)" : ""), h("span", { class: "q" }, stop.quest_name)),
  tickBox(stop.id))));
  const unplaced = h("ul", { class: "stops" }, r.unplaced.map((goal) => h("li", { class: done.has(goal.id) ? "done" : "" },
    h("span", { class: "num", style: `background:${PALETTE[goal.color]};opacity:.55`, title: "Ohne Ort" }, "–"),
    h("label", { class: "txt" }, goal.text + (goal.optional ? " (optional)" : ""), h("span", { class: "q" }, goal.quest_name)),
    tickBox(goal.id))));
  const summary = `${r.stops.length} Stops · ca. ${r.length_m} m` + (app.order ? " · manuelle Reihenfolge" : " · automatisch (nächster Nachbar)");
  return { controls, view, info, list, unplaced, done, summary, hasUnplaced: r.unplaced.length > 0 };
}

function renderRoute() {
  if (app.mode === "route" && app.route && app.route.geo.available) renderRouteMode();
  else renderRouteCard();
}

// Vorschau in der Planung: kleine Karte, Auswahl und Liste. "Route starten" öffnet den Routen-Modus.
function renderRouteCard() {
  const box = $("route");
  const r = app.route;
  if (!r.geo.available) {
    box.replaceChildren(h("div", { class: "card" }, h("h3", {}, "Karte"),
      h("p", { class: "muted" }, "Kartendaten fehlen. Sie werden mit „Daten aktualisieren“ geladen (einmalig, ca. 1 MB)."),
      h("button", { class: "primary", onclick: updateData }, "Kartendaten laden")));
    return;
  }
  const p = routeParts(r, false);
  box.replaceChildren(h("div", { class: "card" },
    h("div", { class: "section-head" }, h("h3", {}, "Karte & Route"),
      h("span", { class: "head-actions" },
        h("button", { class: "small", onclick: exportHtml, title: "Eigenständige HTML-Datei für den zweiten Monitor" }, "Exportieren"),
        h("button", { class: "primary", onclick: startRoute }, "Route starten ▶"))),
    p.controls, p.view, p.info, h("div", { class: "muted small" }, p.summary),
    r.stops.length ? p.list : h("p", { class: "muted small" }, "Keines der gewählten Ziele hat eine Position auf dieser Karte."),
    p.hasUnplaced ? h("div", { class: "need-title" }, "Ohne festen Ort (kein Marker)") : null,
    p.hasUnplaced ? p.unplaced : null));
  p.view.refit();
}

// Routen-Modus: große Karte, daneben die Stops mit Häkchen, Extract-Infos und die Packliste.
async function startRoute() {
  if (!app.selected.size) return;
  if (!app.route) await loadRoute();
  if (!app.route || !app.route.geo.available) {
    alert("Kartendaten fehlen. Bitte zuerst „Daten aktualisieren“ ausführen.");
    return;
  }
  app.mode = "route";
  app.zoom = { z: 1, x: 0, y: 0 };
  renderRoute();
}

function stopRoute() {
  app.mode = "plan";
  app.onTick = null;
  app.zoom = { z: 1, x: 0, y: 0 };
  $("routemode").hidden = true;
  document.body.classList.remove("noscroll");
  if (app.route) renderRouteCard();
}

function packPanel() {
  if (!app.plan || !app.plan.packing.length) return null;
  const checked = loadTicks("pack");
  const rows = app.plan.packing.map((row) => h("li", {}, h("label", {},
    h("input", { type: "checkbox", checked: checked.has(row.key), onchange: (e) => {
      e.target.checked ? checked.add(row.key) : checked.delete(row.key);
      saveTicks("pack", checked);
      e.target.closest("li").querySelector(".what").classList.toggle("done", e.target.checked);
    } }),
    h("span", { class: "what" + (checked.has(row.key) ? " done" : "") }, h("span", { class: "count" }, `${row.count}× `), row.label,
      row.fir ? h("span", { class: "fir" }, "FiR") : null,
      h("span", { class: "for" }, `${SECTION_TITLES[row.section].split(" (")[0]} · ${row.quests.join(", ")}`)))));
  return h("details", { class: "rm-pack" }, h("summary", {}, `Packliste (${rows.length})`), h("ul", { class: "pack" }, rows));
}

function renderRouteMode() {
  const root = $("routemode");
  const r = app.route;
  const p = routeParts(r, true);
  const total = r.stops.length + r.unplaced.length;
  const bar = h("i", {});
  const count = h("span", { class: "muted small" });
  const updateProgress = (done) => {
    const finished = [...r.stops, ...r.unplaced].filter((s) => done.has(s.id)).length;
    bar.style.width = total ? `${(finished / total) * 100}%` : "0%";
    count.textContent = `${finished} von ${total} erledigt`;
  };
  app.onTick = updateProgress;
  updateProgress(p.done);

  const side = h("aside", { class: "rm-side" },
    h("div", { class: "rm-head" },
      h("button", { class: "ghost", onclick: stopRoute, title: "Zurück zur Planung (Esc)" }, "← Planung"),
      h("strong", {}, app.view.map.name), h("span", { class: "spacer" }),
      h("button", { class: "small", onclick: exportHtml, title: "Eigenständige HTML-Datei für den zweiten Monitor" }, "Exportieren")),
    h("div", { class: "rm-scroll" },
      h("div", { class: "progress" }, h("div", { class: "bar" }, bar), count),
      p.controls, p.info,
      h("div", { class: "muted small" }, p.summary),
      r.stops.length ? p.list : h("p", { class: "muted small" }, "Keines der gewählten Ziele hat eine Position auf dieser Karte."),
      p.hasUnplaced ? h("div", { class: "need-title" }, "Ohne festen Ort (kein Marker)") : null,
      p.hasUnplaced ? p.unplaced : null,
      packPanel()));
  const top = document.querySelector(".topbar").offsetHeight;
  root.style.setProperty("--top", top + "px");
  root.replaceChildren(h("div", { class: "rm-map" }, p.view), side);
  root.hidden = false;
  document.body.classList.add("noscroll");
  p.view.refit();
}

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && app.mode === "route" && !document.querySelector("dialog[open]")) stopRoute();
});

function highlight(stopId, on) {
  for (const el of document.querySelectorAll(`.pin[data-stop="${CSS.escape(stopId)}"]`)) el.classList.toggle("hl", on);
}

// Zoomen mit Mausrad, Verschieben per Ziehen. Die Pins behalten über --inv ihre Größe.
function applyZoom(box, view) {
  const { z } = app.zoom;
  const vw = view.clientWidth, vh = view.clientHeight;
  app.zoom.x = Math.min(0, Math.max(vw - vw * z, app.zoom.x));
  app.zoom.y = Math.min(0, Math.max(vh - vh * z, app.zoom.y));
  box.style.transform = `translate(${app.zoom.x}px, ${app.zoom.y}px) scale(${z})`;
  box.style.setProperty("--inv", String(1 / z));
}

function zoomBy(box, view, factor, cx = view.clientWidth / 2, cy = view.clientHeight / 2) {
  const z = Math.min(8, Math.max(1, app.zoom.z * factor));
  const ratio = z / app.zoom.z;
  app.zoom.x = cx - (cx - app.zoom.x) * ratio;
  app.zoom.y = cy - (cy - app.zoom.y) * ratio;
  app.zoom.z = z;
  applyZoom(box, view);
}

function enableMapGestures(box, view) {
  view.addEventListener("wheel", (e) => {
    e.preventDefault();
    const rect = view.getBoundingClientRect();
    zoomBy(box, view, e.deltaY < 0 ? 1.2 : 1 / 1.2, e.clientX - rect.left, e.clientY - rect.top);
  }, { passive: false });
  let last = null;
  view.addEventListener("pointerdown", (e) => { if (e.target.closest(".map-tools")) return; last = { x: e.clientX, y: e.clientY }; view.setPointerCapture(e.pointerId); view.classList.add("dragging"); });
  view.addEventListener("pointermove", (e) => {
    if (!last) return;
    app.zoom.x += e.clientX - last.x; app.zoom.y += e.clientY - last.y;
    last = { x: e.clientX, y: e.clientY };
    applyZoom(box, view);
  });
  const stop = () => { last = null; view.classList.remove("dragging"); };
  view.addEventListener("pointerup", stop);
  view.addEventListener("pointercancel", stop);
}

async function exportHtml() {
  try {
    const result = await api("/api/export", routeBody());
    const link = h("a", { href: URL.createObjectURL(new Blob([result.html], { type: "text/html;charset=utf-8" })), download: result.filename });
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href), 2000);
  } catch (error) {
    alert("Export fehlgeschlagen: " + error.message);
  }
}

// --- Daten & Einstellungen ----------------------------------------------------------------------------------

async function updateData() {
  const buttons = [$("btn-update"), ...document.querySelectorAll("#banner button")];
  buttons.forEach((b) => { b.disabled = true; });
  $("btn-update").textContent = "Lade …";
  try {
    const result = await api("/api/update-data", {});
    $("btn-update").textContent = `Aktualisiert (${result.quests} Quests)`;
    await refreshState();
    await loadMaps();
    if (app.mapKey) await loadMap(app.mapKey);
  } catch (error) {
    alert("Aktualisieren fehlgeschlagen: " + error.message + "\nPrüfe die Internetverbindung. Vorhandene Daten bleiben erhalten.");
    $("btn-update").textContent = "Daten aktualisieren";
  } finally {
    buttons.forEach((b) => { b.disabled = false; });
    setTimeout(() => { $("btn-update").textContent = "Daten aktualisieren"; }, 4000);
  }
}

function openSetup(firstRun) {
  const cfg = app.state.config;
  $("f-logdir").value = cfg.log_dir || app.state.detected_log_dir || "";
  $("f-level").value = cfg.pmc_level ?? "";
  $("f-mode").value = cfg.mode || "pve";
  for (const radio of document.querySelectorAll("input[name=faction]")) radio.checked = radio.value === cfg.faction;
  $("setup-error").textContent = "";
  $("setup-cancel").hidden = firstRun;
  $("setup").addEventListener("cancel", (e) => { if (firstRun) e.preventDefault(); }, { once: true });
  checkLogDir();
  $("setup").showModal();
}

async function checkLogDir() {
  const info = $("f-logdir-info");
  const path = $("f-logdir").value.trim();
  if (!path) { info.textContent = "Leer lassen, um den Ordner automatisch zu suchen."; return; }
  const result = await api("/api/check-log-dir", { path });
  info.textContent = result.ok ? `Gefunden: ${result.sessions} Log-Dateien mit Quest-Daten.` : "Dieser Ordner existiert nicht.";
}

async function saveSetup(event) {
  event.preventDefault();
  const faction = document.querySelector("input[name=faction]:checked");
  try {
    app.state = await api("/api/setup", {
      log_dir: $("f-logdir").value.trim(), pmc_level: $("f-level").value, faction: faction && faction.value, mode: $("f-mode").value,
    });
    $("setup").close();
    await refreshState();
    await loadMaps();
    if (app.mapKey) await loadMap(app.mapKey);
  } catch (error) {
    $("setup-error").textContent = error.message;
  }
}

init().catch((error) => {
  $("quests").replaceChildren(h("p", { class: "error" }, "Start fehlgeschlagen: " + error.message));
});
