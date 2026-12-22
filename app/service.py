"""Die Logik hinter der Weboberfläche. Der Server (server.py) leitet nur Anfragen hierher weiter.

Alle Pfade hängen an einem Wurzelordner, damit der Planer ohne harte Pfade aus jedem entpackten Ordner läuft.
"""
import os
import threading
import time

from . import config, logparser, needs, profile, quests, tarkovdata

TRADER_ORDER = ["Prapor", "Therapist", "Skier", "Peacekeeper", "Mechanic", "Ragman", "Jaeger", "Jäger", "Fence",
                "Lightkeeper", "Ref", "BTR Driver", "BTR Fahrer"]
CATEGORY_SHOWN = ("active", "available")
SECTIONS = ("keys", "bring", "find", "handin", "notes")


class SetupError(ValueError):
    """Ungültige Eingabe bei der Ersteinrichtung. Die Meldung ist für die Oberfläche gedacht."""


class Planner:
    def __init__(self, root):
        self.root = root
        self.config_path = os.path.join(root, "user", "config.json")
        self.profile_path = os.path.join(root, "user", "profile.json")
        self.log_cache_path = os.path.join(root, "user", "log_cache.json")
        self.cache_path = os.path.join(root, "data", "cache.json")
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
            raise SetupError("Bitte ein PMC-Level als Zahl angeben.")
        if not 1 <= level <= 79:
            raise SetupError("Das PMC-Level muss zwischen 1 und 79 liegen.")
        if payload.get("faction") not in ("USEC", "BEAR"):
            raise SetupError("Bitte USEC oder BEAR wählen.")
        if payload.get("mode", "pve") not in ("pve", "pvp"):
            raise SetupError("Unbekannter Spielmodus.")
        log_dir = (payload.get("log_dir") or "").strip() or None
        if log_dir and not os.path.isdir(log_dir):
            raise SetupError("Der Logordner existiert nicht.")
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

    def _quest_row(self, catalog, task, info, overrides):
        row = info[task["id"]]
        trader = catalog.traders.get(task["trader"], {}).get("name", "?")
        return {"id": task["id"], "name": task["name"], "trader": trader, "level": task.get("minPlayerLevel", 0),
                "category": row["category"], "source": row["source"], "ready": bool(row.get("ready")),
                "override": task["id"] in overrides, "trader_hint": row["trader_hint"],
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
                "active": [], "available": [], "anywhere_active": [], "anywhere_available": [], "hidden": {}}
        for bucket, tasks in (("", catalog.tasks_on(group)), ("anywhere_", catalog.tasks_anywhere())):
            for task in tasks:
                category = info[task["id"]]["category"]
                if category in CATEGORY_SHOWN:
                    view[bucket + category].append(self._quest_row(catalog, task, info, overrides))
                elif not bucket:
                    view["hidden"][category] = view["hidden"].get(category, 0) + 1
        for key in ("active", "available", "anywhere_active", "anywhere_available"):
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
        plan = {t["id"]: needs.needs_for_task(catalog, t, group) for t in tasks}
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
            on_map = [o for o in task["objectives"] if self._on_map(catalog, o, group)]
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
                                      "quests": [titles.get(q, "Kartenzugang") for q in row["quests"]],
                                      "key": f"{row['section']}:{'|'.join(row['alts'])}:{int(row['fir'])}"})
        return result

    @staticmethod
    def _on_map(catalog, objective, group):
        groups = catalog.objective_groups(objective)
        return not groups or group in groups

    # --- Markierungen -----------------------------------------------------------------------------------------

    def set_override(self, quest_id, state):
        catalog = self.catalog()
        if catalog is None or quest_id not in catalog.tasks:
            raise SetupError("Unbekannte Quest.")
        with self._lock:
            data = profile.load(self.profile_path)
            if state == "clear":
                profile.clear_override(data, quest_id)
            else:
                profile.set_override(data, quest_id, state)
            profile.save(self.profile_path, data)

    def mark_predecessors(self, quest_id):
        catalog = self.catalog()
        if catalog is None or quest_id not in catalog.tasks:
            raise SetupError("Unbekannte Quest.")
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
            cache = tarkovdata.update(self.cache_path, cfg["mode"], cfg["lang"], progress=lambda _: None)
        self._catalog = None
        return {"quests": len(cache["tasks"]), "maps": len(cache["maps"]), "items": len(cache["items"])}
