"""Benötigte Items je Quest und Karte, aufgeteilt nach mitbringen / im Raid finden.

Items in den Zielen sind Alternativen ("eines von ..."). Eine Zeile steht deshalb für eine Alternativen-Menge
mit Anzahl, nicht für ein einzelnes Item. Zielbeschreibungen (Waffe, Munition, Ort) werden als Hinweis mitgeführt.
"""

# Wie die Ziel-Typen in "mitbringen" bzw. "im Raid finden" einsortiert werden.
_BRING_TYPES = {"plantItem", "plantQuestItem"}
_FIND_TYPES = {"findItem", "findQuestItem"}


SECTIONS = ("keys", "bring", "find", "handin", "notes")


def needs_for_task(catalog, task, group, anywhere=False):
    """Gibt {"keys", "bring", "find", "handin", "notes"} für eine Quest auf einer Karte zurück.

    keys    Schlüssel für die Karte
    bring   in den Raid mitnehmen (Marker, Items zum Platzieren)
    find    im Raid finden
    handin  besorgen und beim Händler abgeben, kein Raid nötig (giveItem/findItem ohne FiR)
    notes   Waffen-/Ausrüstungsvorgaben aus den Zielen
    "Finde X" und "Gib X ab" mit derselben Item-Menge sind ein einziges Bedürfnis und werden nur einmal gezählt.
    """
    needs = {section: [] for section in SECTIONS}
    for needed in task.get("neededKeys", []):
        if catalog.group_of.get(needed.get("map")) == group:
            needs["keys"].append(_need("key", needed["keys"], 1, task))
    # anywhere: Die Quest wurde als "Any location" markiert, dann zählen alle Ziele unabhängig von der Karte.
    objectives = [o for o in task["objectives"] if anywhere or _on_group(catalog, o, group)]
    found_sets = {frozenset(o["items"]): None for o in task["objectives"] if o["type"] == "findItem" and o.get("items")}
    for objective in objectives:
        kind = objective["type"]
        count = objective.get("count") or 1
        for alternatives in objective.get("requiredKeys", []):
            needs["keys"].append(_need("key", alternatives, 1, task, objective))
        if kind in _BRING_TYPES:
            alts = objective.get("items") or ([objective["questItem"]] if objective.get("questItem") else [])
            needs["bring"].append(_need("bring", alts, count, task, objective))
        elif kind == "mark" and objective.get("markerItem"):
            needs["bring"].append(_need("bring", [objective["markerItem"]], 1, task, objective))
        elif kind == "giveItem":
            if objective.get("items") and frozenset(objective["items"]) in found_sets:
                continue  # wird schon durch das passende "Finde"-Ziel abgedeckt
            section = "find" if objective.get("foundInRaid") else "handin"
            needs[section].append(_need(section, objective.get("items"), count, task, objective,
                                        fir=bool(objective.get("foundInRaid"))))
        elif kind == "useItem" and objective.get("useAny"):
            needs["bring"].append(_need("bring", objective["useAny"], count, task, objective))  # z. B. Signalpatrone
        elif kind in _FIND_TYPES:
            alts = objective.get("items") or ([objective["questItem"]] if objective.get("questItem") else [])
            fir = bool(objective.get("foundInRaid")) or any(
                o["type"] == "giveItem" and o.get("foundInRaid") and o.get("items")
                and frozenset(o["items"]) == frozenset(alts) for o in task["objectives"])
            # Quest-Items gibt es nur im Raid. Normale Items ohne FiR-Pflicht lassen sich auch kaufen.
            section = "find" if fir or kind == "findQuestItem" else "handin"
            needs[section].append(_need(section, alts, count, task, objective, fir=fir))
        elif kind == "shoot" and any(objective.get(k) for k in ("usingWeapon", "usingWeaponMods", "wearing", "notWearing")):
            needs["notes"].append(_need("weapon", objective.get("usingWeapon"), 1, task, objective))
        elif kind == "buildWeapon" and objective.get("item"):
            needs["notes"].append(_need("build", [objective["item"]], 1, task, objective))
    return needs


def map_access(catalog, group):
    """Schlüsselkarten, die man für den Zugang zur Karte selbst braucht (Lab, Labyrinth, Icebreaker)."""
    result = {section: [] for section in SECTIONS}
    for map_id, entry in catalog.maps.items():
        if catalog.group_of[map_id] == group and entry.get("accessKeys"):
            result["keys"].append({"kind": "key", "alts": sorted(entry["accessKeys"]), "count": 1, "fir": False,
                                   "quest": None, "text": "Access to the map", "optional": False})
    return result


def _on_group(catalog, objective, group):
    """Ein Ziel zählt für die Karte, wenn es sie nennt oder an keine Karte gebunden ist."""
    groups = catalog.objective_groups(objective)
    return not groups or group in groups


def _need(kind, alternatives, count, task, objective=None, fir=False):
    return {"kind": kind, "alts": sorted(alternatives) if alternatives else None, "count": count, "fir": fir,
            "quest": task["id"], "text": objective["description"] if objective else None,
            "optional": bool(objective and objective.get("optional"))}


def packing_list(catalog, plan):
    """Fasst die Items mehrerer Quests zusammen. plan: {questId: needs}. Gleiche Alternativen-Menge = eine Zeile.

    Mitbringen und Schlüssel: Anzahl = Maximum (derselbe Marker dient mehreren Quests).
    Im Raid finden: Anzahl = Summe (jede Quest braucht ihre eigenen Items).
    """
    rows = {}
    for quest_id, needs in plan.items():
        for section in ("keys", "bring", "find"):  # "handin" und "notes" gehören nicht auf die Packliste
            for need in needs[section]:
                if not need["alts"]:
                    continue
                key = (section, tuple(need["alts"]), need["fir"])
                row = rows.setdefault(key, {"section": section, "alts": need["alts"], "fir": need["fir"],
                                            "count": 0, "quests": []})
                row["count"] = row["count"] + need["count"] if section == "find" else max(row["count"], need["count"])
                if quest_id not in row["quests"]:
                    row["quests"].append(quest_id)
    order = {"keys": 0, "bring": 1, "find": 2}
    return sorted(rows.values(), key=lambda r: (order[r["section"]], describe(catalog, r["alts"]).lower()))


def describe(catalog, alternatives, limit=3):
    """Menschenlesbar: ein Name, "A / B / C" oder "eines von N Items"."""
    if not alternatives:
        return "(any item, see description)"
    names = [catalog.items.get(i, {}).get("name", i) for i in alternatives]
    return " / ".join(names) if len(names) <= limit else f"one of {len(names)} items (e.g. {names[0]})"
