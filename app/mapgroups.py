"""Karten-Varianten zu einer wählbaren Karte zusammenfassen.

BRICHT BEI PATCHES ZUERST: Neue Karten oder Varianten tauchen in den Daten als eigene Map-IDs auf.
Ein Ziel, das z. B. auf beiden Ground-Zero-Varianten erledigt werden kann, nennt beide IDs. Die Gruppen
unten sind aus den gemeinsamen map-Listen der Ziele abgeleitet (siehe docs/api.md).
Unbekannte Karten bilden automatisch eine eigene Gruppe, es geht also nichts verloren.
"""

# Gruppenschlüssel -> normalizedName der Varianten. Die erste Variante liefert den Anzeigenamen.
GROUPS = {
    "factory": ["factory", "night-factory"],
    "ground-zero": ["ground-zero", "ground-zero-21", "ground-zero-tutorial"],
    "the-lab": ["the-lab", "the-lab-dark"],
}

# Nicht spielbar bzw. nur Tutorial: erscheint nicht in der Kartenauswahl.
HIDDEN = {"ground-zero-tutorial"}

# Nennt ein Ziel mindestens so viele Gruppen, gilt es als "überall erledigbar" und bindet die Quest an keine Karte.
ANYWHERE_MIN_GROUPS = 8

_VARIANT_TO_GROUP = {variant: key for key, variants in GROUPS.items() for variant in variants}


def group_key(normalized_name):
    return _VARIANT_TO_GROUP.get(normalized_name, normalized_name)
