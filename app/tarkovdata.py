"""Holt die Spieldaten von json.tarkov.dev und schreibt den schlanken Offline-Cache data/cache.json.

BRICHT BEI PATCHES ZUERST: Endpunkte und Feldnamen. Der GraphQL-Server api.tarkov.dev ist abgeschaltet
(HTTP 410), die flachen JSON-Dateien sind der Ersatz. Felder und Größen stehen in docs/api.md.

Der Cache enthält nur das, was der Planer braucht, und bereits die übersetzten Texte. Danach läuft
alles offline. An die API geht nichts Persönliches, nur GET-Anfragen auf öffentliche Dateien.
"""
import gzip
import json
import os
import time
import urllib.request

BASE = "https://json.tarkov.dev"
USER_AGENT = "tarkov-raid-planner (local personal tool)"
DATASETS = ("tasks", "maps", "items", "traders")

# Listen mit mehr Einträgen (z. B. "irgendein Item", sellItem mit 3500 Items) werden nicht gespeichert.
MAX_ALTERNATIVES = 60

# Aus den Zielen entfernt, weil schwer und nicht für die Planung gebraucht (zones/possibleLocations werden gekürzt).
_OBJECTIVE_DROP = {"zones", "possibleLocations"}


def fetch(path):
    """Lädt eine JSON-Datei (gzip) und gibt (Daten, Last-Modified) zurück."""
    request = urllib.request.Request(BASE + path, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(request, timeout=180) as response:
        body = response.read()
        if response.headers.get("Content-Encoding") == "gzip":
            body = gzip.decompress(body)
        payload = json.loads(body)
        return payload.get("data", payload), response.headers.get("Last-Modified")


def fetch_all(mode, lang, progress=print):
    """Lädt alle Datensätze samt Übersetzungen (gewählte Sprache und Englisch als Rückfall)."""
    raw, stamps = {}, {}
    # Hauptdatei, gewählte Sprache und Englisch als Rückfall. Ist Englisch gewählt, ist es nur einmal dabei.
    suffixes = ["", f"_{lang}"] + (["_en"] if lang != "en" else [])
    for name in DATASETS:
        for suffix in suffixes:
            key = name + suffix
            progress(f"  loading /{mode}/{key} ...")
            raw[key], stamps[key] = fetch(f"/{mode}/{key}")
    return raw, stamps


def build_cache(raw, mode, lang):
    """Reine Funktion: Rohdaten -> schlanker Cache. Testbar ohne Netz."""
    strings = {}
    for name in DATASETS:
        strings[name] = {**raw.get(f"{name}_en", {}), **raw.get(f"{name}_{lang}", {})}

    def text(dataset, key):
        return strings[dataset].get(key) or key

    task_data = raw["tasks"]
    quest_items = _as_dict(task_data.get("questItems"))
    item_table = {**_as_dict(raw["items"].get("items")), **quest_items}

    maps = {}
    for map_id, entry in _as_dict(raw["maps"].get("maps")).items():
        maps[map_id] = {
            "id": map_id,
            "normalizedName": entry.get("normalizedName"),
            "name": text("maps", entry["name"]),
            "players": entry.get("players"),
            "raidDuration": entry.get("raidDuration"),
            "rotation": entry.get("coordinateToCardinalRotation"),
            "accessKeys": entry.get("accessKeys") or [],
            "minLevel": entry.get("minPlayerLevel"), "maxLevel": entry.get("maxPlayerLevel"),
            "extracts": [_extract(e, lambda key: text("maps", key)) for e in entry.get("extracts", [])],
            "switches": [{"id": s.get("id"), "name": text("maps", s.get("name") or ""), "position": s.get("position"),
                          "switchType": s.get("switchType")} for s in entry.get("switches", [])],
            "spawns": [{"position": s["position"], "zone": s.get("zoneName")} for s in entry.get("spawns", [])
                       if "player" in s.get("categories", []) and set(s.get("sides", [])) & {"pmc", "all"}],
        }

    tasks, used = {}, set()
    for task_id, task in _as_dict(task_data["tasks"]).items():
        slim = _slim_task(task, lambda key: text("tasks", key))
        tasks[task_id] = slim
        _collect_ids(slim["objectives"], item_table, used)
        _collect_ids(slim.get("neededKeys", []), item_table, used)
    for entry in maps.values():  # Zugangsschlüssel der Karte und Bezahl-Items der Extracts
        _collect_ids([entry["accessKeys"], [e["transferItem"] for e in entry["extracts"]]], item_table, used)

    # Normale Items werden in items_<sprache> übersetzt, Quest-Items in tasks_<sprache>.
    item_strings = {**strings["tasks"], **strings["items"]}
    items = {}
    for item_id in used:
        source = item_table[item_id]
        items[item_id] = {"name": item_strings.get(source.get("name", "")) or source.get("normalizedName") or item_id,
                          "short": item_strings.get(source.get("shortName", "")) or "",
                          "quest": item_id in quest_items}

    traders = {tid: {"name": text("traders", t["name"])} for tid, t in _as_dict(raw["traders"]).items()
               if isinstance(t, dict) and "name" in t}

    return {"meta": {"mode": mode, "lang": lang, "source": BASE, "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S")},
            "maps": maps, "tasks": tasks, "items": items, "traders": traders}


def _as_dict(value):
    """Einige Dateien liefern Dicts nach ID, andere Listen. Beides auf Dict nach ID bringen."""
    if isinstance(value, dict):
        return value
    return {entry["id"]: entry for entry in value or []}


def _extract(entry, text):
    """"key" ist der interne Name (Quests verweisen per exitName darauf), "name" der übersetzte Anzeigename."""
    return {"id": entry["id"], "key": entry.get("name"), "name": text(entry.get("name") or ""),
            "faction": entry.get("faction"),
            "position": entry.get("position"), "switches": entry.get("switches") or [],
            "transferItem": entry.get("transferItem")}


def _slim_task(task, text):
    objectives = []
    for objective in task.get("objectives", []):
        slim = {k: v for k, v in objective.items() if k not in _OBJECTIVE_DROP and v not in (None, [], {})}
        slim["description"] = text(objective["description"])
        if len(slim.get("items", [])) > MAX_ALTERNATIVES:
            slim["items"], slim["itemsAny"] = None, True
        zones = [{"map": z["map"], "position": z["position"]} for z in objective.get("zones") or [] if z.get("position")]
        if zones:
            slim["zones"] = zones
        spots = [{"map": p["map"], "positions": p["positions"]} for p in objective.get("possibleLocations") or []]
        if spots:
            slim["spots"] = spots
        objectives.append(slim)
    fail_on = [{"task": c["task"], "status": c["status"]} for c in task.get("failConditions", [])
               if c.get("type") == "taskStatus" and c.get("task")]
    result = {k: task.get(k) for k in ("id", "trader", "factionName", "minPlayerLevel", "kappaRequired",
                                       "lightkeeperRequired", "wikiLink", "map", "taskRequirements",
                                       "traderRequirements", "neededKeys")}
    # Only the kinds ("globalVariable", "dialogue") of the extra requirements are kept: the planner cannot evaluate them,
    # it only needs to know that a quest has them.
    other = [r.get("type") for r in task.get("otherRequirements") or []]
    result.update(name=text(task["name"]), objectives=objectives, failOn=fail_on, otherRequirements=other)
    return {k: v for k, v in result.items() if v not in (None, [])}


def _collect_ids(value, item_table, used):
    """Sammelt alle Item-IDs, die irgendwo in einer verschachtelten Struktur als String oder id-Feld vorkommen."""
    if isinstance(value, str):
        if value in item_table:
            used.add(value)
    elif isinstance(value, dict):
        for child in value.values():
            _collect_ids(child, item_table, used)
    elif isinstance(value, list):
        for child in value:
            _collect_ids(child, item_table, used)


def update(cache_path, mode, lang, progress=print, maps_dir=None):
    """Lädt Spieldaten und (wenn maps_dir gesetzt) Kartenbilder. Ein Fehler bei den Bildern lässt die Daten gelten."""
    raw, stamps = fetch_all(mode, lang, progress)
    cache = build_cache(raw, mode, lang)
    if maps_dir:
        try:
            from . import mapassets
            mapassets.update(maps_dir, progress)
        except Exception as error:  # Bilder sind nur Anzeige, die Planung funktioniert auch ohne
            progress(f"  Map images could not be loaded: {error}")
    cache["meta"]["upstream"] = {k: v for k, v in stamps.items() if v}
    os.makedirs(os.path.dirname(cache_path), exist_ok=True)
    tmp = cache_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(cache, handle, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, cache_path)
    return cache


def load(cache_path):
    with open(cache_path, encoding="utf-8") as handle:
        return json.load(handle)
