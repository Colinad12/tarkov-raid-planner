"""Lädt Kartenbilder (SVG) und Karten-Metadaten für die Anzeige. Danach läuft alles offline.

BRICHT BEI PATCHES ZUERST: Quelle und Format von maps.json bei tarkov.dev (siehe geo.py).
Bilder: the-hideout/tarkov-dev-svg-maps, CC BY-NC-SA 4.0 (Namensnennung in data/maps/ATTRIBUTION.txt).
Metadaten (Bounds, Transformation, Drehung): the-hideout/tarkov-dev, MIT-Lizenz.
Es wird nur die Grundebene jeder Karte angezeigt, die übrigen Stockwerke werden ausgeblendet.
"""
import json
import os
import urllib.request
import xml.etree.ElementTree as ET

MAPS_JSON_URL = "https://raw.githubusercontent.com/the-hideout/tarkov-dev/main/src/data/maps.json"
USER_AGENT = "tarkov-raid-planner (local personal tool)"
SVG_NS = "http://www.w3.org/2000/svg"

ATTRIBUTION = """Kartenbilder und Karten-Metadaten
================================

Die SVG-Karten in diesem Ordner stammen aus dem Projekt "Escape from Tarkov SVG Maps"
(https://github.com/the-hideout/tarkov-dev-svg-maps) der tarkov.dev-Community, Autoren u. a. Shebuka.
Lizenz: Creative Commons Attribution-NonCommercial-ShareAlike 4.0 (CC BY-NC-SA 4.0),
https://creativecommons.org/licenses/by-nc-sa/4.0/

Das heisst: Nutzung und Weitergabe nur nicht-kommerziell, mit dieser Namensnennung, und Bearbeitungen unter
derselben Lizenz. Die Dateien wurden bearbeitet: Stockwerke ausser der Grundebene sind per CSS ausgeblendet.

Bounds, Transformation und Drehung in maps.json stammen aus https://github.com/the-hideout/tarkov-dev (MIT-Lizenz).
Spieldaten: https://tarkov.dev. Escape from Tarkov ist eine Marke von Battlestate Games.
"""


def _get(url):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=120) as response:
        return response.read()


def process_svg(text, base_layer):
    """Blendet alle obersten Ebenen ausser der Grundebene aus. Gibt (svg_text, view_box) zurück."""
    ET.register_namespace("", SVG_NS)
    ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")
    root = ET.fromstring(text)
    for child in list(root):
        if child.tag != f"{{{SVG_NS}}}g" or not child.get("id"):
            continue
        if child.get("id") == base_layer or child.get("data-keep-with-group") == base_layer:
            continue
        child.set("class", (child.get("class", "") + " hidden-layer").strip())
    style = ET.Element(f"{{{SVG_NS}}}style")
    style.text = ".hidden-layer{display:none}"
    root.insert(0, style)
    view_box = [float(v) for v in root.get("viewBox", "").replace(",", " ").split()]
    return ET.tostring(root, encoding="unicode"), view_box if len(view_box) == 4 else None


def update(dest_dir, progress=print):
    """Lädt maps.json und alle SVGs nach dest_dir. Gibt die Metadaten zurück."""
    os.makedirs(dest_dir, exist_ok=True)
    entries = json.loads(_get(MAPS_JSON_URL))
    result = {}
    for entry in entries:
        for variant in entry["maps"]:
            if variant.get("projection") != "interactive":
                continue
            info = {key: variant.get(key) for key in ("bounds", "svgBounds", "transform", "coordinateRotation", "svgLayer")}
            info.update(svg=None, viewBox=None)
            if variant.get("svgPath"):
                progress(f"  loading map {entry['normalizedName']} ...")
                svg, view_box = process_svg(_get(variant["svgPath"]).decode("utf-8"), variant.get("svgLayer"))
                name = entry["normalizedName"] + ".svg"
                with open(os.path.join(dest_dir, name), "w", encoding="utf-8") as handle:
                    handle.write(svg)
                info.update(svg=name, viewBox=view_box)
            result[entry["normalizedName"]] = info
    with open(os.path.join(dest_dir, "maps.json"), "w", encoding="utf-8") as handle:
        json.dump(result, handle, indent=1)
    with open(os.path.join(dest_dir, "ATTRIBUTION.txt"), "w", encoding="utf-8") as handle:
        handle.write(ATTRIBUTION)
    return result


def load(dest_dir):
    """Karten-Metadaten oder {} wenn noch nicht geladen."""
    try:
        with open(os.path.join(dest_dir, "maps.json"), encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return {}
