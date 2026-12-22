"""Einfache Reihenfolge der Stops: Nearest-Neighbour von Spawn bis Extract.

Bewusst simpel (keine Optimierung): Die Reihenfolge muss nur plausibel und nachvollziehbar sein.
Entfernungen werden in Spielkoordinaten (x/z) gemessen, die Höhe wird ignoriert.
"""
import math


def distance(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def order_stops(stops, start=None, end=None):
    """Sortiert Stops per Nearest-Neighbour.

    stops: Liste von {"id", "points": [(x, z), ...]}. Ein Stop mit mehreren Punkten ist eine Auswahl (Alternativen),
           besucht wird der Punkt, der gerade am nächsten liegt. Rückgabe: [(stop, besuchter_punkt), ...]
    start: (x, z) des Spawns. Fehlt er, beginnt die Route beim Stop, der am weitesten vom Extract (end) entfernt ist.
    """
    remaining = [s for s in stops if s["points"]]
    if not remaining:
        return []
    current = start
    if current is None:
        if end is not None:
            far = max(remaining, key=lambda s: min(distance(p, end) for p in s["points"]))
            current = far["points"][0]
        else:
            current = remaining[0]["points"][0]
    ordered = []
    while remaining:
        best = min(((distance(current, p), stop, p) for stop in remaining for p in stop["points"]), key=lambda c: c[0])
        _, stop, point = best
        ordered.append((stop, point))
        remaining.remove(stop)
        current = point
    return ordered


def total_length(ordered, start=None, end=None):
    """Gesamtlänge der Route in Spielmetern, zur Anzeige."""
    path = ([start] if start else []) + [point for _, point in ordered] + ([end] if end else [])
    return sum(distance(a, b) for a, b in zip(path, path[1:]))


def spawn_areas(spawns, project):
    """Fasst Spawn-Punkte zu Gegenden zusammen: 3x3-Raster über das Kartenbild.

    spawns: [{"position": {"x", "z"}}]. project(x, z) -> (u, v). Die Zonennamen der Spawns sind GUIDs und taugen nicht
    als Name, deshalb heißen die Gegenden nach ihrer Lage im Bild ("Oben links", "Mitte", ...).
    """
    names = [["Oben links", "Oben", "Oben rechts"], ["Links", "Mitte", "Rechts"], ["Unten links", "Unten", "Unten rechts"]]
    cells = {}
    for spawn in spawns:
        x, z = spawn["position"]["x"], spawn["position"]["z"]
        u, v = project(x, z)
        col, row = min(2, max(0, int(u * 3))), min(2, max(0, int(v * 3)))
        cells.setdefault((row, col), []).append((x, z, u, v))
    areas = []
    for (row, col), points in sorted(cells.items()):
        areas.append({"key": f"{row}{col}", "label": names[row][col], "count": len(points),
                      "x": sum(p[0] for p in points) / len(points), "z": sum(p[1] for p in points) / len(points),
                      "u": sum(p[2] for p in points) / len(points), "v": sum(p[3] for p in points) / len(points)})
    return areas
