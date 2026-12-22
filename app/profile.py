"""profile.json: manuelle Quest-Overrides. Sie gewinnen immer gegen den Log-Parser und werden nie überschrieben.

Format: {"overrides": {"<questId>": {"state": "done"|"active"|"ready"|"failed", "via": "<questId>"|null,
                                     "ts": <Unix-Sekunden>, "at": "<Zeit>"}}}
"ts" ist der Zeitpunkt der Markierung: Ein Log-Event, das danach eintritt (z. B. die Abgabe nach "Ziel erfüllt"),
löst die Markierung ab. Markierungen ohne "ts" gelten immer.
"via" merkt sich, welche Quest per "alle Vorgänger erledigt" diese Markierung ausgelöst hat. So lassen
sich solche Sammel-Markierungen in der UI ausblenden oder gemeinsam zurücknehmen.
"""
import json
import os
import time

STATES = ("done", "active", "ready", "failed")  # ready = "Ziel erfüllt", im Log nicht ableitbar


def load(path):
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        if isinstance(data.get("overrides"), dict):
            if not isinstance(data.get("anywhere"), dict):
                data["anywhere"] = {}
            return data
    except (OSError, ValueError):
        pass
    return {"overrides": {}, "anywhere": {}}


def set_anywhere(profile, quest_id, flag):
    """Markiert eine Quest als "Any location": Sie erscheint dann auf jeder Karte und alle ihre Ziele zählen."""
    if flag:
        profile.setdefault("anywhere", {})[quest_id] = True
    else:
        profile.setdefault("anywhere", {}).pop(quest_id, None)


def save(path, profile):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(profile, handle, indent=2)
    os.replace(tmp, path)


def set_override(profile, quest_id, state, via=None):
    if state not in STATES:
        raise ValueError(f"Unbekannter Status: {state}")
    profile["overrides"][quest_id] = {"state": state, "via": via, "ts": int(time.time()),
                                      "at": time.strftime("%Y-%m-%dT%H:%M:%S")}


def clear_override(profile, quest_id):
    profile["overrides"].pop(quest_id, None)


def mark_predecessors_done(profile, catalog, quest_id):
    """Setzt alle Vorgänger als erledigt, außer solche mit bereits gesetztem eigenem Override."""
    marked = []
    for pred in sorted(catalog.predecessors(quest_id)):
        if pred not in profile["overrides"]:
            set_override(profile, pred, "done", via=quest_id)
            marked.append(pred)
    return marked


def clear_bulk(profile, via):
    """Nimmt alle Markierungen zurück, die durch "Vorgänger erledigt" von dieser Quest ausgelöst wurden."""
    for quest_id in [q for q, o in profile["overrides"].items() if o.get("via") == via]:
        del profile["overrides"][quest_id]
