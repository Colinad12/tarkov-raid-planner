"""Spielkoordinaten -> Position im Kartenbild (Anteile 0..1).

BRICHT BEI PATCHES ZUERST: Die Abbildung ist aus dem Quellcode von tarkov.dev (MIT) übernommen
(src/pages/map/index.jsx: getCRS, applyRotation, pos). Dort gilt:
  Position (x, y, z) -> lat = z, lng = x -> Drehung um coordinateRotation -> Leaflet-Transformation
  (x' = t0*lng + t1, y' = -t2*lat + t3). Das Bild liegt zwischen den beiden Ecken von svgBounds (sonst bounds).
Bounds-Einträge sind [x, z]-Paare. Die Karten-Metadaten liegen in data/maps/maps.json (siehe mapassets.py).
"""
import math


def _rotate(lng, lat, degrees):
    if not degrees:
        return lng, lat
    angle = math.radians(degrees)
    cos, sin = math.cos(angle), math.sin(angle)
    return lng * cos - lat * sin, lng * sin + lat * cos


class MapGeo:
    def __init__(self, meta):
        transform = meta.get("transform") or [1, 0, 1, 0]
        self._sx, self._mx, self._sy, self._my = transform[0], transform[1], -transform[2], transform[3]
        self._rotation = meta.get("coordinateRotation") or 0
        bounds = meta.get("svgBounds") or meta["bounds"]
        lngs = sorted((bounds[0][0], bounds[1][0]))
        lats = sorted((bounds[0][1], bounds[1][1]))
        north_west = self._pixel(lngs[0], lats[1])
        south_east = self._pixel(lngs[1], lats[0])
        self._x0, self._x1 = sorted((north_west[0], south_east[0]))
        self._y0, self._y1 = sorted((north_west[1], south_east[1]))

    def _pixel(self, lng, lat):
        lng, lat = _rotate(lng, lat, self._rotation)
        return self._sx * lng + self._mx, self._sy * lat + self._my

    @property
    def aspect(self):
        """Breite durch Höhe des Kartenbereichs."""
        return (self._x1 - self._x0) / (self._y1 - self._y0)

    def project(self, x, z):
        """Gibt (u, v) zurück: Anteil von links und von oben im Kartenbild."""
        px, py = self._pixel(x, z)
        return (px - self._x0) / (self._x1 - self._x0), (py - self._y0) / (self._y1 - self._y0)
