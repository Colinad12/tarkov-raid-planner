# Spieldaten: tarkov.dev JSON-API

> **Bricht bei Patches zuerst.** Stand der Untersuchung: 22.12.2026, alle Angaben aus echten Abrufen.

## Wichtig: GraphQL ist abgeschaltet

`https://api.tarkov.dev/graphql` war ab 21.07.2026 ausgefallen (HTTP 503) und antwortet heute mit **HTTP 410**:

```json
{"errors":["GraphQL server retired. Use JSON API instead: https://tarkov.dev/api"]}
```

Bestätigt durch das offizielle Issue [the-hideout/tarkov-api #474](https://github.com/the-hideout/tarkov-api/issues/474),
wo ein Maintainer auf die JSON-API verweist. Introspection ist damit nicht mehr möglich. Die Felder unten stammen aus den
tatsächlich abgerufenen Dateien. Der Planer nutzt deshalb **`https://json.tarkov.dev`** statt GraphQL.

Die Webseite `tarkov.dev/api` ist per Cloudflare für Skripte gesperrt (HTTP 403) und wird nicht abgerufen.
`json.tarkov.dev` ist öffentlich und ohne Schlüssel nutzbar. Der Planer schickt nur GET-Anfragen, keine persönlichen Daten.

## Endpunkte

Liste: `GET https://json.tarkov.dev/endpoints`. Spielmodi: `regular`, `pve`, `pvp-season`.

| Datei | Inhalt |
|---|---|
| `/{modus}/tasks` | Quests, Quest-Items, Achievements, Prestige |
| `/{modus}/maps` | Karten, Extracts, Spawns, Schalter, Bosse, Loot-Container (8,8 MB) |
| `/{modus}/items` | Items inkl. Flohmarkt (17 MB) |
| `/{modus}/traders` | Händler |
| `/{modus}/{datei}_{sprache}` | Übersetzungen, z. B. `/pve/tasks_de`, `/pve/items_en` |

- Sprachen: cs, de, en, es, es-mx, fr, hu, id, it, ja, ko, pl, pt, ro, ru, sk, th, tr, vn, zh.
- Antworten sind gzip-komprimiert (`Accept-Encoding: gzip`) und in `{"data": ...}` verpackt.
- **Texte sind Übersetzungsschlüssel.** `task.name` ist z. B. `"<id> name"`, `objective.description` ist die Objective-ID.
  Der Text steht in `tasks_de` als flache Map `Schlüssel -> Text`. Der Planer löst beim Abruf auf: gewählte Sprache,
  dann Englisch, dann den Rohschlüssel.
- Quest-Items werden in `tasks_<sprache>` übersetzt, normale Items in `items_<sprache>`.
- Die Daten sind **pro Modus getrennt**. Für PvE: `/pve/...`. 502 Quests (PvE) gegenüber 506 (regular).
- Es gibt Lücken: einzelne neue Quests fehlen zeitweise (siehe Issue #474 und tarkov-data-manager #886). Beispiel aus
  deinen Logs: `<quest id>` steht in keiner der beiden Dateien und erscheint als "unbekannte Quest".

## Aufbau `tasks`

`data.tasks` ist ein Dict nach Quest-ID (gleich `task.id`). Schlüssel je Quest: `id, name, normalizedName, trader,
factionName, minPlayerLevel, kappaRequired, lightkeeperRequired, wikiLink, map, taskRequirements, traderRequirements,
failConditions, neededKeys, objectives, startRewards, finishRewards, gameMode, restartable, ...`

- `map` ist bei 245 von 502 Quests `null`. Die Karte der Quest muss aus den Zielen abgeleitet werden (siehe unten).
- `taskRequirements`: `[{"task": "<id>", "status": ["complete"]}]`. Beobachtete Status-Listen: `["complete"]` (198),
  `["active"]` (12), `["active","complete"]` (7), `["complete","failed"]` (3), `["failed"]` (2).
- `traderRequirements`: `[{"trader": "<id>", "requirementType": "level", "compareMethod": ">=", "value": 2}]`.
  Wird ignoriert (kein Loyalty-Feintuning), nur als Hinweis "Händlerstufe nötig" geführt.
- `failConditions`: Typen `taskStatus` (35), `shoot`, `extract` u. a. `taskStatus` mit `status: ["complete"]` bedeutet:
  Die Quest scheitert/ist blockiert, sobald die genannte andere Quest erledigt ist (ausschließende Quests).
- `neededKeys`: `[{"map": "<mapId>", "keys": ["<itemId>", ...]}]`. `keys` sind Alternativen.
- `factionName`: `null`/`"Any"`, `"USEC"` oder `"BEAR"`.

### Ziele (`objectives[]`)

Typen (Anzahl, PvE): giveItem 281, visit 204, shoot 191, findItem 144, plantItem 127, findQuestItem 108, giveQuestItem 95,
extract 77, mark 74, buildWeapon 30, plantQuestItem 15, traderLevel 10, taskStatus 9, useItem 9, sellItem 5, skill 5,
globalVariable 4, experience 2, traderStanding 1, dialogue 1.

Gemeinsame Felder: `id, description, type, optional, count, maps` (Map-IDs, leer = überall). Typspezifisch:
`items` (Alternativen!), `foundInRaid`, `requiredKeys` (Liste von Alternativen-Listen), `markerItem`, `questItem`,
`usingWeapon`, `usingWeaponMods`, `wearing`, `targetNames`, `distance`, `exitName`, `exitStatus`, `item`, `containsAll`.

**Item-Listen sind Alternativen.** "Erste Schritte" verlangt `count: 3` aus ca. 50 möglichen Items, ein `sellItem`-Ziel
nennt 3546 Items. Der Cache speichert Listen mit mehr als 60 Einträgen nicht (`itemsAny: true`). Die Packliste zeigt
"3× eines von N Items".

### Welche Felder liefern Koordinaten

Koordinaten sind Spielkoordinaten `{x, y, z}` (Karte = x/z, y ist die Höhe). **537 von 1392 Zielen haben eine Position**.

| Feld | Ziel-Typen | Inhalt |
|---|---|---|
| `objective.zones[]` | visit (194 von 204), plantItem (120/127), mark (71/74), shoot (20/191), useItem, plantQuestItem | `{id, map, position, size, outline[], top, bottom}` |
| `objective.possibleLocations[]` | findQuestItem (alle 108) | `{map, positions[]}` mehrere mögliche Fundorte je Karte |
| *keine* | giveItem, findItem, extract, giveQuestItem, buildWeapon, shoot (meist), skill, ... | nur Beschreibung, kein Marker |

Ziele ohne Position erscheinen in der Liste, aber ohne Kartenmarker. Der Cache behält nur `map` + `position`
(Umrisse werden verworfen).

## Aufbau `maps`

`data.maps` ist ein Dict nach Map-ID (17 Karten). Je Karte: `id, name, normalizedName, players, raidDuration,
coordinateToCardinalRotation, extracts, spawns, switches, transits, bosses, lootContainers, accessKeys, ...`

- **Extracts** (162): `{id, name, faction, position, outline, switch, switches, transferItem}`.
  `faction`: `pmc` (74), `scav` (55), `shared` (18), `null` (15). 35 Extracts haben einen `switch`
  (Kraftschalter u. ä.), 20 ein `transferItem` (`{item, count}`, z. B. Bezahlung).
  **Es gibt kein Feld für Flare oder Geld-Bedingungen.** Wo `transferItem` und `switch` fehlen, zeigt der Planer
  "Bedingung unbekannt" statt etwas zu erfinden.
- **Spawns**: `{position, sides, categories, zoneName}`. Der Cache behält nur Spieler-Spawns (`categories` enthält `player`,
  `sides` enthält `pmc` oder `all`).
- **Schalter** `switches[]`: `{id, name, position, switchType, activates[], door}`.
- Extract-Namen (`"Gate m"`, `"Cellars"`) sind bereits Klartext, die Übersetzungsdatei enthält dafür keine Einträge.

### Karten-Varianten

Ziele nennen oft mehrere Varianten derselben Karte. Häufigste gemeinsame `maps`-Listen: factory + night-factory (37),
ground-zero + ground-zero-21 (26), the-lab + the-lab-dark (6). Daraus ergeben sich die Gruppen in `app/mapgroups.py`.
Ein Ziel, das 8 oder mehr Gruppen nennt (z. B. "irgendeine Karte"), bindet die Quest an keine Karte.
`ground-zero-tutorial` wird ausgeblendet, Karten ohne Quests (z. B. Terminal) erscheinen nicht in der Auswahl.

## Kartenbilder und Koordinaten-Umrechnung

Die JSON-Dateien enthalten **keine** Kartenbilder und keine Umrechnung Spiel -> Bild. Quelle dafür ist das Repo
[the-hideout/tarkov-dev](https://github.com/the-hideout/tarkov-dev) (Lizenz MIT), Datei `src/data/maps.json`:
je Karte `svgPath` (z. B. `https://assets.tarkov.dev/maps/svg/StreetsOfTarkov.svg`), `bounds`, `svgBounds`, `transform`,
`coordinateRotation`, Stockwerks-Layer. `app/mapassets.py` lädt beides beim Aktualisieren nach `data/maps/`
(`maps.json` + ein SVG je Karte + `ATTRIBUTION.txt`). Danach läuft die Karte offline.

**Umrechnung** (aus `src/pages/map/index.jsx` von tarkov.dev, umgesetzt in `app/geo.py`, an Customs, Factory (90°),
Interchange und Reserve visuell geprüft): Position `(x, y, z)` -> `lat = z, lng = x` -> Drehung um `coordinateRotation`
(`x' = x*cos - y*sin`, `y' = x*sin + y*cos`) -> `px = t0*lng + t1`, `py = -t2*lat + t3`. Das Bild liegt zwischen den Ecken von
`svgBounds` (sonst `bounds`). `bounds`-Einträge sind `[x, z]`-Paare. Als Anteil im Bild: `u = (px - px_min) / Breite`,
`v = (py - py_min) / Höhe`. Es wird nur die Grundebene angezeigt (`svgLayer`), alle anderen obersten Gruppen werden ausgeblendet.

**Karten ohne Bild:** Für The Lab, The Labyrinth und Icebreaker gibt es in `maps.json` Bounds und Transformation, aber kein
SVG. Dort zeigt der Planer ein Koordinatenraster statt des Bildes, Marker und Route funktionieren trotzdem.

**Spawn-Gegenden:** Die `zoneName`-Werte der Spawns sind GUIDs. Der Planer fasst die Spieler-Spawns deshalb in einem 3x3-Raster
über das Kartenbild zusammen ("Oben links", "Mitte" ...).

Die SVG-Karten stammen aus dem separaten Repo `the-hideout/tarkov-dev-svg-maps` (Autor u. a. Shebuka) und stehen unter
**CC BY-NC-SA 4.0** (laut dessen README; eine LICENSE-Datei gibt es nicht). Das erlaubt die Weitergabe für
**nicht-kommerzielle** Zwecke mit Namensnennung und gleicher Lizenz bei Bearbeitungen. Für ein privates Tool, das du an
einen Kumpel schickst, ist das in Ordnung, wenn die ZIP einen Hinweis mit Autor und Lizenz enthält (kommt in die README)
und nichts davon verkauft wird. Die Dateien sind per `urllib` ladbar (`assets.tarkov.dev/maps/svg/*.svg`,
z. B. Streets 335 KB), man kann sie also mitliefern oder beim Aktualisieren herunterladen.

## Was im Cache steht

`data/cache.json` (ca. 1 MB statt ca. 29 MB Rohdaten): `meta` (Modus, Sprache, Abrufzeit, Last-Modified je Datei),
`maps` (gekürzt), `tasks` (gekürzt, mit übersetzten Texten, `failOn`), `items` (nur die von Zielen/Schlüsseln
referenzierten, ca. 1200), `traders`. Der Cache enthält ausschließlich öffentliche Spieldaten, nichts aus deinen Logs.
