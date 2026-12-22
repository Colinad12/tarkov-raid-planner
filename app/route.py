"""Simple stop order: nearest neighbour from the spawn to the extract.

Deliberately simple (no optimisation): the order only has to be plausible and easy to follow.
Distances are measured in game coordinates (x/z), the height is ignored.
"""
import math


def distance(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def order_stops(stops, start=None, end=None):
    """Sortiert Stops per Nearest-Neighbour.

    stops: list of {"id", "points": [(x, z), ...]}. A stop with several points is a choice (alternatives),
           the point that is closest right now is visited. Returns: [(stop, visited_point), ...]
    start: (x, z) of the spawn. Without it the route begins at the stop farthest from the extract (end).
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
    """Total length of the route in game metres, for display."""
    path = ([start] if start else []) + [point for _, point in ordered] + ([end] if end else [])
    return sum(distance(a, b) for a, b in zip(path, path[1:]))


def spawn_areas(spawns, project):
    """Groups spawn points into areas: a 3x3 grid over the map image.

    spawns: [{"position": {"x", "z"}}]. project(x, z) -> (u, v). The zone names of the spawns are GUIDs and are useless
    as names, so the areas are named after their position in the image ("Top left", "Center", ...).
    """
    names = [["Top left", "Top", "Top right"], ["Left", "Center", "Right"], ["Bottom left", "Bottom", "Bottom right"]]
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
