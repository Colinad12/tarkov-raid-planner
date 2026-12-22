import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import exporter, geo, mapassets, route  # noqa: E402


def meta(rotation=0, bounds=((0, 0), (100, 100)), svg_bounds=None, transform=(1, 0, 1, 0)):
    return {"bounds": [list(b) for b in bounds], "svgBounds": svg_bounds, "transform": list(transform),
            "coordinateRotation": rotation}


class Geo(unittest.TestCase):
    def test_no_rotation_north_is_up(self):
        mapgeo = geo.MapGeo(meta())
        self.assertEqual(mapgeo.project(25, 75), (0.25, 0.25))  # hohes z = oben
        self.assertEqual(mapgeo.project(0, 0), (0.0, 1.0))
        self.assertAlmostEqual(mapgeo.aspect, 1.0)

    def test_rotation_180_flips_both_axes(self):
        u, v = geo.MapGeo(meta(rotation=180)).project(25, 75)
        self.assertAlmostEqual(u, 0.75)
        self.assertAlmostEqual(v, 0.75)

    def test_rotation_90_swaps_axes_and_aspect(self):
        mapgeo = geo.MapGeo(meta(rotation=90, bounds=((0, 0), (200, 100))))
        self.assertAlmostEqual(mapgeo.aspect, 0.5)  # Breite und Höhe tauschen
        for x, z in ((0, 0), (200, 100), (50, 20)):
            u, v = mapgeo.project(x, z)
            self.assertTrue(-1e-9 <= u <= 1 + 1e-9 and -1e-9 <= v <= 1 + 1e-9, (x, z, u, v))

    def test_svg_bounds_define_the_image_box(self):
        mapgeo = geo.MapGeo(meta(bounds=((0, 0), (100, 100)), svg_bounds=[[0, 0], [50, 50]]))
        self.assertEqual(mapgeo.project(25, 25), (0.5, 0.5))
        self.assertGreater(mapgeo.project(75, 25)[0], 1)  # außerhalb des Bildes

    def test_transform_scale_cancels_out(self):
        a = geo.MapGeo(meta(transform=(1, 0, 1, 0))).project(30, 60)
        b = geo.MapGeo(meta(transform=(0.38, 12, 0.38, -7))).project(30, 60)
        self.assertAlmostEqual(a[0], b[0])
        self.assertAlmostEqual(a[1], b[1])


class Route(unittest.TestCase):
    def stop(self, sid, *points):
        return {"id": sid, "points": list(points)}

    def test_nearest_neighbour_from_start(self):
        stops = [self.stop("far", (100, 0)), self.stop("near", (10, 0)), self.stop("mid", (50, 0))]
        self.assertEqual([s["id"] for s, _ in route.order_stops(stops, start=(0, 0), end=(200, 0))], ["near", "mid", "far"])

    def test_without_start_begins_farthest_from_extract(self):
        stops = [self.stop("a", (10, 0)), self.stop("b", (100, 0)), self.stop("c", (190, 0))]
        self.assertEqual([s["id"] for s, _ in route.order_stops(stops, end=(200, 0))], ["a", "b", "c"])

    def test_alternatives_visit_the_nearest_point(self):
        stops = [self.stop("choice", (500, 0), (20, 0)), self.stop("fix", (60, 0))]
        ordered = route.order_stops(stops, start=(0, 0))
        self.assertEqual([(s["id"], p) for s, p in ordered], [("choice", (20, 0)), ("fix", (60, 0))])

    def test_empty_and_pointless_stops(self):
        self.assertEqual(route.order_stops([]), [])
        self.assertEqual(route.order_stops([self.stop("x")]), [])

    def test_total_length(self):
        ordered = [({"id": "a"}, (3, 4)), ({"id": "b"}, (3, 14))]
        self.assertAlmostEqual(route.total_length(ordered, start=(0, 0), end=(3, 20)), 5 + 10 + 6)

    def test_spawn_areas_named_by_position_in_image(self):
        spawns = [{"position": {"x": 10, "z": 90}}, {"position": {"x": 12, "z": 88}}, {"position": {"x": 50, "z": 50}}]
        areas = route.spawn_areas(spawns, geo.MapGeo(meta()).project)
        self.assertEqual({a["label"]: a["count"] for a in areas}, {"Top left": 2, "Center": 1})
        self.assertAlmostEqual(next(a for a in areas if a["label"] == "Top left")["x"], 11)


SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100">'
       '<g id="Ground_Level"><rect width="1" height="1"/></g><g id="Second_Floor"><rect/></g>'
       '<g id="Basement" data-keep-with-group="Ground_Level"><rect/></g><g><rect/></g></svg>')


class MapAssets(unittest.TestCase):
    def test_only_base_layer_stays_visible(self):
        text, view_box = mapassets.process_svg(SVG, "Ground_Level")
        self.assertEqual(view_box, [0, 0, 200, 100])
        self.assertIn(".hidden-layer{display:none}", text)
        self.assertEqual(text.count("hidden-layer\""), 1)  # nur Second_Floor
        self.assertIn('id="Second_Floor" class="hidden-layer"', text.replace("class=\"hidden-layer\" id=\"Second_Floor\"",
                                                                          'id="Second_Floor" class="hidden-layer"'))

    def test_missing_view_box(self):
        _, view_box = mapassets.process_svg('<svg xmlns="http://www.w3.org/2000/svg"><g id="x"/></svg>', "x")
        self.assertIsNone(view_box)

    def test_load_without_files_is_empty(self):
        self.assertEqual(mapassets.load(os.path.join(os.path.dirname(__file__), "gibt-es-nicht")), {})


def point(u=0.5, v=0.5):
    return {"x": 0, "z": 0, "u": u, "v": v, "outside": False}


class Exporter(unittest.TestCase):
    def data(self, **override):
        stop = {"id": "q:o", "n": 1, "color": 0, "quest": "q", "quest_name": "Quest <b>fett</b>",
                "text": '<script>alert(1)</script>', "type": "visit", "optional": True, "points": [point(), point(0.2, 0.2)],
                "visit": {"u": 0.5, "v": 0.5}}
        data = {"title": "Customs", "generated": "22.12.2026 16:00", "image_bytes": b"<svg xmlns='http://www.w3.org/2000/svg'/>",
                "aspect": 1.9, "route": {"stops": [stop], "length_m": 123, "unplaced": [
                    {"id": "q:x", "quest": "q", "quest_name": "Zweite <i>Quest</i>", "text": "Töte 5 Scavs", "type": "shoot",
                     "optional": False, "color": 1}]},
                "plan": {"access": [], "quests": [{"id": "q", "name": "Quest <b>fett</b>", "needs": {
                    "keys": [], "bring": [{"label": "Marker", "count": 2, "fir": False, "text": None, "optional": False, "alts": []}],
                    "find": [], "handin": [], "notes": []}, "objectives": []}],
                    "packing": [{"section": "bring", "count": 2, "fir": False, "label": "Marker", "alts": [], "quests": ["Quest"], "key": "k"}]},
                "spawn": {"label": "Links", "u": 0.1, "v": 0.5},
                "extract": {"label": "Tor", "u": 0.9, "v": 0.5, "conditions": ["Schalter nötig: x"], "required_by": ["Quest"],
                            "switch_points": [{"name": "x", "u": 0.8, "v": 0.4, "outside": False}]}}
        data.update(override)
        return data

    def test_is_self_contained_and_escaped(self):
        page = exporter.render(self.data())
        self.assertNotIn("<script", page)  # weder eigenes noch fremdes Skript
        self.assertNotIn("<b>fett</b>", page)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", page)
        self.assertIn("data:image/svg+xml;base64,", page)
        for forbidden in ("http://", "https://", "src='/", 'src="/', "<link"):
            self.assertNotIn(forbidden, page.replace("http://www.w3.org", ""), forbidden)

    def test_contains_route_extract_and_packing(self):
        page = exporter.render(self.data())
        for text in ("Raid plan · Customs", "Schalter nötig: x", "Packing list", "Marker", "123 m", "Required by: Quest", "Spawn: Links"):
            self.assertIn(text, page)
        self.assertEqual(page.count("class='pin '"), 1)  # ein Haupt-Pin, der zweite Punkt ist eine Alternative
        self.assertIn("polyline", page)

    def test_goals_without_position_are_shown_escaped(self):
        page = exporter.render(self.data())
        self.assertIn("No fixed location (no marker)", page)
        self.assertIn("Töte 5 Scavs", page)
        self.assertIn("Zweite &lt;i&gt;Quest&lt;/i&gt;", page)
        self.assertNotIn("No fixed location", exporter.render(self.data(route={"stops": [], "length_m": 0, "unplaced": []})))

    def test_map_without_image_uses_grid_and_no_extract_is_fine(self):
        page = exporter.render(self.data(image_bytes=None, extract=None, spawn=None))
        self.assertIn("class=grid", page)
        self.assertNotIn("data:image", page)
        self.assertNotIn("<h2>Extract</h2>", page)


if __name__ == "__main__":
    unittest.main()
