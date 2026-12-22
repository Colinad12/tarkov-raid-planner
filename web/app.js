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

const app = { state: null, maps: [], mapKey: null, view: null, selected: new Set(), plan: null, openPreds: new Set(), busy: false };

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
  renderQuests();
  await loadPlan();
}

// --- Missionsliste ------------------------------------------------------------------------------------------

function renderQuests() {
  const view = app.view;
  $("quests-title").textContent = "Missionen · " + view.map.name;
  const root = $("quests");
  const nodes = [];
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
  loadPlan();
}

async function loadPlan() {
  const box = $("result");
  if (!app.selected.size) {
    app.plan = null;
    box.replaceChildren(h("p", { class: "muted" }, "Hake Missionen an, dann erscheinen hier Items und Packliste."));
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

// Abgehakte Packliste gilt nur für den aktuellen Log-Stand: Nach einer neuen Runde (neuer Log-Eintrag) beginnt sie leer.
function loadPackChecked() {
  const saved = store.get("pack:" + app.mapKey, {});
  return new Set(saved.stand === app.view.log.stand ? saved.keys : []);
}
function savePackChecked(checked) {
  store.set("pack:" + app.mapKey, { stand: app.view.log.stand, keys: [...checked] });
}

function renderPlan() {
  const plan = app.plan;
  const packChecked = loadPackChecked();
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
        savePackChecked(packChecked);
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
