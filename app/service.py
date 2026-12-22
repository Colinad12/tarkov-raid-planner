"""Die Logik hinter der Weboberfläche. Der Server (server.py) leitet nur Anfragen hierher weiter.

Alle Pfade hängen an einem Wurzelordner, damit der Planer ohne harte Pfade aus jedem entpackten Ordner läuft.
"""
import os
import threading
import time

from . import config, exporter, geo, logparser, mapassets, mapgroups, needs, profile, quests, route, tarkovdata

TRADER_ORDER = ["Prapor", "Therapist", "Skier", "Peacekeeper", "Mechanic", "Ragman", "Jaeger", "Fence",
                "Lightkeeper", "Ref", "BTR Driver"]
CATEGORY_SHOWN = ("active", "available")
SECTIONS = ("keys", "bring", "find", "handin", "notes")
# Ziel-Typen, die im Raid erledigt werden. Abgaben beim Händler, Level, Skills usw. gehören nicht in die Route.
RAID_TYPES = {"shoot", "extract", "findItem", "findQuestItem", "plantItem", "plantQuestItem", "mark", "useItem", "visit"}


class SetupError(ValueError):
    """Ungültige Eingabe bei der Ersteinrichtung. Die Meldung ist für die Oberfläche gedacht."""


class Planner:
    def __init__(self, root):
        self.root = root
        self.config_path = os.path.join(root, "user", "config.json")
        self.profile_path = os.path.join(root, "user", "profile.json")
        self.log_cache_path = os.path.join(root, "user", "log_cache.json")
        self.cache_path = os.path.join(root, "data", "cache.json")
        self.maps_dir = os.path.join(root, "data", "maps")
        self._lock = threading.RLock()
        self._catalog = None
        self._catalog_stamp = None

    # --- Grunddaten -------------------------------------------------------------------------------------------

    def config(self):
        return config.load(self.config_path)

    def catalog(self):
        """Katalog aus data/cache.json, wird bei geänderter Datei neu geladen. None, wenn keine Daten vorhanden."""
        try:
            stamp = os.stat(self.cache_path).st_mtime
        except OSError:
            return None
        with self._lock:
            if self._catalog is None or stamp != self._catalog_stamp:
                self._meta = tarkovdata.load(self.cache_path)
                self._catalog = quests.Catalog(self._meta)
                self._catalog_stamp = stamp
            return self._catalog

    def log_dir(self):
        """Konfigurierter Logordner. Wird einmal automatisch gefunden und dann gespeichert, damit nicht bei jedem
        Karten-Wechsel alle Laufwerke durchsucht werden (ein getrenntes Netzlaufwerk würde das ausbremsen)."""
        cfg = self.config()
        if cfg["log_dir"] and os.path.isdir(cfg["log_dir"]):
            return cfg["log_dir"]
        found = config.find_log_dir()
        if found:
            with self._lock:
                cfg["log_dir"] = found
                config.save(cfg, self.config_path)
        return found

    def state(self):
        cfg = self.config()
        catalog = self.catalog()
        return {
            "configured": cfg["pmc_level"] is not None and cfg["faction"] in ("USEC", "BEAR"),
            "config": {k: cfg[k] for k in ("log_dir", "mode", "pmc_level", "faction")},
            "detected_log_dir": config.find_log_dir(),
            "has_data": catalog is not None,
            "has_maps": bool(mapassets.load(self.maps_dir)),
            "data": ({k: self._meta["meta"].get(k) for k in ("mode", "lang", "fetched_at")} if catalog else None),
        }

    # --- Einrichtung ------------------------------------------------------------------------------------------

    def check_log_dir(self, path):
        if not path or not os.path.isdir(path):
            return {"ok": False, "sessions": 0}
        return {"ok": True, "sessions": len(logparser.find_push_logs(path))}

    def setup(self, payload):
        try:
            level = int(payload.get("pmc_level"))
        except (TypeError, ValueError):
            raise SetupError("Please enter the PMC level as a number.")
        if not 1 <= level <= 79:
            raise SetupError("The PMC level must be between 1 and 79.")
        if payload.get("faction") not in ("USEC", "BEAR"):
            raise SetupError("Please choose USEC or BEAR.")
        if payload.get("mode", "pve") not in ("pve", "pvp"):
            raise SetupError("Unknown game mode.")
        log_dir = (payload.get("log_dir") or "").strip() or None
        if log_dir and not os.path.isdir(log_dir):
            raise SetupError("The log folder does not exist.")
        with self._lock:
            cfg = self.config()
            cfg.update(pmc_level=level, faction=payload["faction"], mode=payload.get("mode", "pve"), log_dir=log_dir)
            config.save(cfg, self.config_path)
        return self.state()

    # --- Log-Abgleich -----------------------------------------------------------------------------------------

    def sync(self):
        """Inkrementeller Abgleich mit den Logs. Ohne Logordner läuft der Planer nur mit manuellen Markierungen weiter."""
        started = time.perf_counter()
        log_dir = self.log_dir()
        if not log_dir or not os.path.isdir(log_dir):
            return {"found": False, "stand": None, "stand_text": None, "files": 0, "read": 0, "new_events": 0,
                    "ms": 0}, {"version": logparser.CACHE_VERSION, "files": {}}
        with self._lock:
            cache, stats = logparser.sync(log_dir, self.log_cache_path)
        stand = logparser.log_stand(cache)
        stats.update(found=True, stand=stand, ms=round((time.perf_counter() - started) * 1000),
                     stand_text=time.strftime("%d.%m. %H:%M", time.localtime(stand)) if stand else None)
        return stats, cache

    def _states(self, catalog):
        cfg = self.config()
        stats, cache = self.sync()
        log_status = logparser.derive_status(cache, cfg["mode"])
        overrides = profile.load(self.profile_path)["overrides"]
        states = quests.infer(catalog, quests.known_states(log_status, overrides))
        info = quests.classify(catalog, states, cfg["pmc_level"], cfg["faction"])
        return stats, log_status, overrides, states, info

    # --- Sichten ----------------------------------------------------------------------------------------------

    def maps(self):
        catalog = self.catalog()
        if catalog is None:
            return []
        return [{"key": key, "name": name} for key, name in catalog.map_choices()]

    def anywhere_ids(self):
        """Quests, die der Nutzer als "Any location" markiert hat."""
        return set(profile.load(self.profile_path)["anywhere"])

    def _quest_row(self, catalog, task, info, overrides, flagged=(), automatic=False):  # automatic: location is "any"
        row = info[task["id"]]
        trader = catalog.traders.get(task["trader"], {}).get("name", "?")
        # any_location: "manual" = vom Nutzer markiert, "auto" = laut Daten an keine Karte gebunden, sonst None
        any_location = "manual" if task["id"] in flagged else ("auto" if automatic else None)
        return {"id": task["id"], "name": task["name"], "trader": trader, "level": task.get("minPlayerLevel", 0),
                "category": row["category"], "source": row["source"], "ready": bool(row.get("ready")),
                "override": task["id"] in overrides, "trader_hint": row["trader_hint"], "any_location": any_location,
                "gate": row.get("gate"),
                "wiki": task.get("wikiLink"), "has_preds": bool(task.get("taskRequirements"))}

    @staticmethod
    def _sorted(rows):
        def key(row):
            trader = row["trader"]
            return (TRADER_ORDER.index(trader) if trader in TRADER_ORDER else 99, trader, row["name"].lower())
        return sorted(rows, key=key)

    def map_view(self, group):
        """Alles für die Missionsliste einer Karte. Gleicht vorher mit dem Log ab."""
        catalog = self.catalog()
        if catalog is None or group not in dict(catalog.map_choices()):
            return None
        stats, log_status, overrides, states, info = self._states(catalog)
        view = {"map": {"key": group, "name": catalog.group_names[group]}, "log": stats,
                "level_known": self.config()["pmc_level"] is not None,
                "unknown_quests": sorted(q for q in log_status if q not in catalog.tasks),
                "active": [], "available": [], "anywhere_active": [], "anywhere_available": [], "gated": [], "hidden": {}}
        flagged = self.anywhere_ids()
        free = {t["id"]: t for t in catalog.tasks_anywhere()}  # laut Daten an keine Karte gebunden
        free.update({i: catalog.tasks[i] for i in flagged if i in catalog.tasks})  # vom Nutzer als Any location markiert
        bound = [t for t in catalog.tasks_on(group) if t["id"] not in flagged]
        for bucket, tasks in (("", bound), ("anywhere_", list(free.values()))):
            for task in tasks:
                category = info[task["id"]]["category"]
                if category in CATEGORY_SHOWN:
                    view[bucket + category].append(self._quest_row(catalog, task, info, overrides, flagged, bool(bucket)))
                elif category == "gated" and not bucket:  # any-location quests would repeat on every map
                    view["gated"].append(self._quest_row(catalog, task, info, overrides, flagged, False))
                elif not bucket:
                    view["hidden"][category] = view["hidden"].get(category, 0) + 1
        for key in ("active", "available", "anywhere_active", "anywhere_available", "gated"):
            view[key] = self._sorted(view[key])
        return view

    def predecessors(self, quest_id):
        """Vorgänger einer Quest mit ihrem aktuellen Stand, nur auf Wunsch angezeigt."""
        catalog = self.catalog()
        if catalog is None or quest_id not in catalog.tasks:
            return None
        _, _, overrides, _, info = self._states(catalog)
        rows = [self._quest_row(catalog, catalog.tasks[p], info, overrides) for p in catalog.predecessors(quest_id)]
        return {"quest": quest_id, "predecessors": self._sorted(rows),
                "bulk_marked": sum(1 for o in overrides.values() if o.get("via") == quest_id)}

    def plan(self, group, quest_ids):
        """Benötigte Items je gewählter Quest und zusammengefasste Packliste."""
        catalog = self.catalog()
        if catalog is None or group not in dict(catalog.map_choices()):
            return None
        tasks = [catalog.tasks[q] for q in quest_ids if q in catalog.tasks]
        flagged = self.anywhere_ids()
        plan = {t["id"]: needs.needs_for_task(catalog, t, group, anywhere=t["id"] in flagged) for t in tasks}
        access = needs.map_access(catalog, group)
        if access["keys"]:
            plan["_map"] = access

        def render(need):
            alts = need["alts"] or []
            return {"label": needs.describe(catalog, need["alts"]), "count": need["count"], "fir": need["fir"],
                    "text": need["text"], "optional": need["optional"],
                    "alts": [catalog.items.get(i, {}).get("name", i) for i in alts] if len(alts) > 3 else []}

        result = {"quests": [], "access": [render(n) for n in access["keys"]], "packing": []}
        for task in tasks:
            on_map = [o for o in task["objectives"] if task["id"] in flagged or self._on_map(catalog, o, group)]
            result["quests"].append({
                "id": task["id"], "name": task["name"], "needs": {s: [render(n) for n in plan[task["id"]][s]] for s in SECTIONS},
                "objectives": [{"text": o["description"], "optional": bool(o.get("optional")), "here": o in on_map}
                               for o in task["objectives"]]})
        titles = {t["id"]: t["name"] for t in tasks}
        for row in needs.packing_list(catalog, plan):
            result["packing"].append({"section": row["section"], "count": row["count"], "fir": row["fir"],
                                      "label": needs.describe(catalog, row["alts"]),
                                      "alts": [catalog.items.get(i, {}).get("name", i) for i in row["alts"]]
                                      if len(row["alts"]) > 3 else [],
                                      "quests": [titles.get(q, "Map access") for q in row["quests"]],
                                      "key": f"{row['section']}:{'|'.join(row['alts'])}:{int(row['fir'])}"})
        return result

    # --- Karte und Route --------------------------------------------------------------------------------------

    def _geo(self, group):
        meta = mapassets.load(self.maps_dir).get(group)
        return (geo.MapGeo(meta), meta) if meta and meta.get("bounds") else (None, None)

    @staticmethod
    def _point(mapgeo, x, z):
        u, v = mapgeo.project(x, z)
        outside = not (0 <= u <= 1 and 0 <= v <= 1)
        return {"x": x, "z": z, "u": min(1, max(0, u)), "v": min(1, max(0, v)), "outside": outside}

    def _stops(self, catalog, tasks, group, mapgeo):
        """Ein Stop je Ziel mit Position auf dieser Karte. Mehrere Punkte eines Ziels sind Alternativen."""
        stops = []
        for index, task in enumerate(tasks):
            for objective in task["objectives"]:
                raw = [z["position"] for z in objective.get("zones", []) if catalog.group_of.get(z["map"]) == group]
                for spot in objective.get("spots", []):
                    if catalog.group_of.get(spot["map"]) == group:
                        raw += spot["positions"]
                seen, points = set(), []
                for position in raw:  # dieselbe Position auf Karten-Varianten (z. B. Ground Zero / 21+) nur einmal
                    key = (round(position["x"]), round(position["z"]))
                    if key not in seen:
                        seen.add(key)
                        points.append(self._point(mapgeo, position["x"], position["z"]))
                if points:
                    stops.append({"id": f"{task['id']}:{objective['id']}", "quest": task["id"], "quest_name": task["name"],
                                  "text": objective["description"], "type": objective["type"],
                                  "optional": bool(objective.get("optional")), "color": index % 8, "points": points})
        return stops

    def _unplaced(self, catalog, tasks, group, placed_ids, flagged=()):
        """Raid-Ziele dieser Karte ohne Position. Sie stehen in der Liste, nur eben ohne Marker."""
        result = []
        for index, task in enumerate(tasks):
            found_sets = {frozenset(o["items"]) for o in task["objectives"] if o["type"] == "findItem" and o.get("items")}
            for objective in task["objectives"]:
                kind = objective["type"]
                stop_id = f"{task['id']}:{objective['id']}"
                if stop_id in placed_ids or not (task["id"] in flagged or self._on_map(catalog, objective, group)):
                    continue
                if kind not in RAID_TYPES and not (kind == "giveItem" and objective.get("foundInRaid")):
                    continue
                if kind == "giveItem" and objective.get("items") and frozenset(objective["items"]) in found_sets:
                    continue  # "Gib X ab" ist mit dem passenden "Finde X" schon abgedeckt
                result.append({"id": stop_id, "quest": task["id"], "quest_name": task["name"], "text": objective["description"],
                               "type": kind, "optional": bool(objective.get("optional")), "color": index % 8})
        return result

    def _variants(self, catalog, group):
        """Karten-Varianten, die für das konfigurierte Level gelten (z. B. Ground Zero bis Level 20 oder ab 21)."""
        level = self.config()["pmc_level"]
        maps = [m for m in catalog.maps.values()
                if catalog.group_of[m["id"]] == group and m["normalizedName"] not in mapgroups.HIDDEN]
        if level is not None:
            fitting = [m for m in maps if (m.get("minLevel") or 0) <= level <= (m.get("maxLevel") or 100)]
            maps = fitting or maps
        return maps

    def _extracts(self, catalog, group, mapgeo, tasks):
        variants = [m for m in self._variants(catalog, group) if m["extracts"]]
        required = {}
        for task in tasks:
            for objective in task["objectives"]:
                if objective["type"] == "extract" and objective.get("exitName"):
                    required.setdefault(objective["exitName"], []).append(task["name"])
        result = []
        for entry in variants:
            switches = {s["id"]: s for s in entry["switches"]}
            # Ein Schalter, der an jedem Extract der Karte hängt (Customs: 28 von 28), ist ein Datenartefakt und
            # keine echte Bedingung. Er wird nur als schwacher Hinweis gezeigt.
            on_every_extract = set.intersection(*[set(e.get("switches") or []) for e in entry["extracts"]]) \
                if len(entry["extracts"]) > 1 else set()
            for extract in entry["extracts"]:
                if not extract.get("position") or extract.get("faction") not in ("pmc", "shared", None):
                    continue
                conditions, hard = [], 0
                if extract.get("faction") == "shared":
                    conditions.append("Shared extract (scavs can use it too)")
                if extract.get("faction") is None:
                    conditions.append("Faction not given in the data")
                if "flare" in (extract.get("key") or "").lower():
                    conditions.append("Flare needed (derived from the extract name, not from the data)")
                    hard += 1
                switch_points = []
                for switch_id in extract.get("switches") or []:
                    switch = switches.get(switch_id)
                    if switch and switch.get("position"):
                        name = switch["name"] if switch.get("name") and not switch["name"].startswith("switch_") \
                            else "Switch (white marker on the map)"
                        if switch_id in on_every_extract:
                            conditions.append(f"Switch per data: {name} (listed for every extract on this map, "
                                              "probably not needed everywhere)")
                        else:
                            conditions.append(f"Switch needed: {name}")
                            hard += 1
                        switch_points.append({"name": name, **self._point(mapgeo, switch["position"]["x"], switch["position"]["z"])})
                transfer = extract.get("transferItem")
                if transfer:
                    item = catalog.items.get(transfer["item"], {}).get("name", transfer["item"])
                    conditions.append(f"Hand-in needed: {transfer.get('count', 1)}× {item}")
                    hard += 1
                label = extract["name"] + (f" ({entry['name']})" if len(variants) > 1 else "")
                result.append({"id": extract["id"], "label": label, "faction": extract.get("faction"),
                               "conditions": conditions, "warn": hard > 0, "switch_points": switch_points,
                               "required_by": required.get(extract.get("key"), []),
                               **self._point(mapgeo, extract["position"]["x"], extract["position"]["z"])})
        return sorted(result, key=lambda e: e["label"].lower())

    def route_view(self, group, quest_ids, spawn_key=None, extract_id=None, order=None):
        """Karte, Stops, Spawn-Gegenden und Extracts. Die Reihenfolge kommt aus Nearest-Neighbour oder aus `order`."""
        catalog = self.catalog()
        if catalog is None or group not in dict(catalog.map_choices()):
            return None
        mapgeo, meta = self._geo(group)
        if mapgeo is None:
            return {"geo": {"available": False}, "stops": [], "unplaced": [], "spawn_areas": [], "extracts": [],
                    "spawn": None, "extract": None, "length_m": 0}
        tasks = [catalog.tasks[q] for q in quest_ids if q in catalog.tasks]
        stops = {s["id"]: s for s in self._stops(catalog, tasks, group, mapgeo)}
        extracts = self._extracts(catalog, group, mapgeo, tasks)
        spawns = [s for m in self._variants(catalog, group) for s in m["spawns"]]
        areas = route.spawn_areas(spawns, mapgeo.project)
        extract = next((e for e in extracts if e["id"] == extract_id), None)
        if extract is None and extract_id is None:  # nicht gewählt (anders als "" = bewusst keiner): Quest-Pflicht vorschlagen
            wanted = [e for e in extracts if e["required_by"]]
            extract = wanted[0] if len(wanted) == 1 else None
        area = next((a for a in areas if a["key"] == spawn_key), None)
        start = (area["x"], area["z"]) if area else None
        end = (extract["x"], extract["z"]) if extract else None
        if order:  # manuelle Reihenfolge (Drag & Drop): jeder Stop wird an seinem nächstgelegenen Punkt besucht
            ids = [i for i in order if i in stops] + [i for i in stops if i not in order]
            ordered, here = [], start
            for stop_id in ids:
                points = stops[stop_id]["points"]
                point = points[0] if here is None else min(points, key=lambda p: route.distance(here, (p["x"], p["z"])))
                ordered.append((stops[stop_id], point))
                here = (point["x"], point["z"])
        else:
            ordered = route.order_stops([{**s, "points": [(p["x"], p["z"]) for p in s["points"]]} for s in stops.values()],
                                        start, end)
            ordered = [(stops[s["id"]], next(p for p in stops[s["id"]]["points"] if (p["x"], p["z"]) == pt))
                       for s, pt in ordered]
        result_stops = [{**{k: v for k, v in s.items()}, "n": n, "visit": {"u": p["u"], "v": p["v"]}}
                        for n, (s, p) in enumerate(ordered, 1)]
        image = f"/maps/{meta['svg']}" if meta.get("svg") else None
        return {"geo": {"available": True, "image": image, "aspect": mapgeo.aspect}, "stops": result_stops,
                "unplaced": self._unplaced(catalog, tasks, group, set(stops), self.anywhere_ids()), "spawn_areas": areas, "spawn": area["key"] if area else None, "extracts": extracts,
                "extract": extract["id"] if extract else None,
                "length_m": round(route.total_length([(s, (p["x"], p["z"])) for s, p in ordered], start, end))}

    def export_html(self, group, quest_ids, spawn_key=None, extract_id=None, order=None):
        """Baut die eigenständige HTML-Datei und legt eine Kopie in export/ ab. Gibt (Dateiname, HTML) zurück."""
        catalog = self.catalog()
        plan = self.plan(group, quest_ids)
        view = self.route_view(group, quest_ids, spawn_key, extract_id, order)
        if catalog is None or plan is None or view is None or not view["geo"]["available"]:
            raise SetupError("Map data is missing. Please run \"Update data\" first.")
        meta = mapassets.load(self.maps_dir)[group]
        image = None
        if meta.get("svg"):
            with open(os.path.join(self.maps_dir, meta["svg"]), "rb") as handle:
                image = handle.read()
        document = exporter.render({
            "title": catalog.group_names[group], "generated": time.strftime("%d.%m.%Y %H:%M"), "image_bytes": image,
            "aspect": view["geo"]["aspect"], "route": view, "plan": plan,
            "spawn": next((a for a in view["spawn_areas"] if a["key"] == view["spawn"]), None),
            "extract": next((e for e in view["extracts"] if e["id"] == view["extract"]), None)})
        filename = f"raid-{group}-{time.strftime('%Y%m%d-%H%M%S')}.html"
        os.makedirs(os.path.join(self.root, "export"), exist_ok=True)
        with open(os.path.join(self.root, "export", filename), "w", encoding="utf-8") as handle:
            handle.write(document)
        return filename, document

    @staticmethod
    def _on_map(catalog, objective, group):
        groups = catalog.objective_groups(objective)
        return not groups or group in groups

    # --- Markierungen -----------------------------------------------------------------------------------------

    def set_override(self, quest_id, state):
        catalog = self.catalog()
        if catalog is None or quest_id not in catalog.tasks:
            raise SetupError("Unknown quest.")
        with self._lock:
            data = profile.load(self.profile_path)
            if state == "clear":
                profile.clear_override(data, quest_id)
            else:
                profile.set_override(data, quest_id, state)
            profile.save(self.profile_path, data)

    def set_overrides(self, quest_ids, state):
        """Setzt mehrere Quests auf einmal (z. B. "Mark all done"). Gleiche Regeln wie set_override."""
        catalog = self.catalog()
        known = [q for q in quest_ids if catalog is not None and q in catalog.tasks]
        with self._lock:
            data = profile.load(self.profile_path)
            for quest_id in known:
                profile.set_override(data, quest_id, state)
            profile.save(self.profile_path, data)
        return len(known)

    def set_anywhere(self, quest_id, flag):
        catalog = self.catalog()
        if catalog is None or quest_id not in catalog.tasks:
            raise SetupError("Unknown quest.")
        with self._lock:
            data = profile.load(self.profile_path)
            profile.set_anywhere(data, quest_id, bool(flag))
            profile.save(self.profile_path, data)

    def mark_predecessors(self, quest_id):
        catalog = self.catalog()
        if catalog is None or quest_id not in catalog.tasks:
            raise SetupError("Unknown quest.")
        with self._lock:
            data = profile.load(self.profile_path)
            marked = profile.mark_predecessors_done(data, catalog, quest_id)
            profile.save(self.profile_path, data)
        return len(marked)

    def unmark_predecessors(self, quest_id):
        with self._lock:
            data = profile.load(self.profile_path)
            profile.clear_bulk(data, quest_id)
            profile.save(self.profile_path, data)

    # --- Spieldaten -------------------------------------------------------------------------------------------

    def update_data(self):
        cfg = self.config()
        with self._lock:
            cache = tarkovdata.update(self.cache_path, cfg["mode"], cfg["lang"], progress=lambda _: None,
                                      maps_dir=self.maps_dir)
        self._catalog = None
        return {"quests": len(cache["tasks"]), "maps": len(cache["maps"]), "items": len(cache["items"])}
