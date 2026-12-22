# Log-Format: Quest-Events in `push-notifications_*.log`

> **Bricht bei Patches zuerst.** Alles hier beruht auf Logs von EFT 1.3.5.1.49322
> (several sessions). Nach einem Spiel-Patch gegen echte Dateien neu prüfen.

## Fundort

```
<Logordner>\log_<YYYY.MM.DD>_<HH-MM-SS>_<Version>\<YYYY.MM.DD_HH-MM-SS_Version> push-notifications_000.log
```

- Ein Unterordner pro Spielsitzung. Jede Datei enthält nur die Events ihrer eigenen Sitzung.
- Dateien per Muster `*push-notifications_*.log` suchen, nicht nur `_000` (Rotation ist möglich).
- Die aktuelle Sitzung wächst während des Spiels. Parser müssen mit einem halb geschriebenen
  Block am Dateiende umgehen können.

## Aufbau der Datei

Ein Event besteht aus einer Kopfzeile und einem mehrzeiligen JSON-Block:

```
2025-03-13 20:12:03.123|1.3.5.1.49322|Info|push-notifications|Got notification | ChatMessageReceived
{
  "type": "new_message",
  "eventId": "<EVENT_ID>",
  "dialogId": "5a7c2eca46aef81a7ca2145d",
  "message": {
    "_id": "<MSG_ID>",
    "uid": "5a7c2eca46aef81a7ca2145d",
    "type": 10,
    "dt": 1741699483,
    "text": "quest started",
    "templateId": "5ac346a886f7744e1b083d67 description",
    ...
  }
}
```

Weitere Kopfzeilen ohne Quest-Bezug (ignorieren): `GroupMatch*`, `UserConfirmed`,
`UserRoomStarted`, `RagfairOfferSold`, `ExpansionsAccountBonusesAdded`,
`LobbyNotificationsChannel: ...`.

## Quest-Events

Quest-Ereignisse sind `ChatMessageReceived` mit `message.type` ∈ {10, 11, 12}.

| `message.type` | `templateId`-Suffix   | Bedeutung        | Im Log gesehen |
|---------------:|-----------------------|------------------|----------------|
| 10             | `description`         | Quest angenommen | 83×            |
| 12             | `successMessageText`  | Quest abgegeben  | 7×             |
| 11             | `failMessageText`     | fehlgeschlagen   | 0× (Annahme aus dem Spielprotokoll, ungeprüft) |
| 2, 4           | `0`                   | kein Quest-Bezug | ignorieren     |

Felder:

- **Quest-ID** = erstes Token von `message.templateId` (`"<questId> <suffix>"`).
- **Händler** = `dialogId` (gleich `message.uid`). Nur zur Gegenprüfung gegen die API, nicht zur Zuordnung.
- **Zeit** = `message.dt` (Unix-Sekunden). Die Zeit der Kopfzeile weicht um ca. 1 s ab.
- **`text` ignorieren.** Auf Typ-12-Nachrichten steht ebenfalls `"quest started"`.
- `items.data[]` enthält Belohnungen. Für den Planer irrelevant, enthält interne IDs.

Händler-IDs (dialogId): Prapor `54cb50c76803fa8b248b4571`, Therapist `54cb57776803fa99248b456e`,
Skier `58330581ace78e27b8b10cee`, Peacekeeper `5935c25fb3acc3127c3d8cd9`,
Mechanic `5a7c2eca46aef81a7ca2145d`, Ragman `5ac3b934156ae10c4430e83c`, Jaeger `5c0647fdd443bc2504c2d371`.

## Was im Log NICHT steht (geprüft)

Alle Logtypen (`backend`, `application`, `output`, `errors`, `network-messages`) wurden nach
`"qid"`, `AvailableForStart`, `AvailableForFinish`, `MarkedAsFailed` und `"status": <Zahl>` durchsucht: **0 Treffer**.

- `backend_*.log` listet nur URLs und Zeiten (`/client/quest/getMainQuestsList`), nie die Antwort.
- `output_*.log` / `errors_*.log` enthalten Quest-Stacktraces (`Quest with id … wasn't found! Side = Pmc`),
  keine Statuswerte.

Folgen:

1. **Der Status „Ziel erfüllt" ist aus den Logs nicht ableitbar.** Es gibt kein Event dafür.
   Er kann nur manuell gesetzt werden (Override in `profile.json`).
2. **„Verfügbar" gibt es im Log nie.** Das wird aus Vorgängern + Level berechnet.
3. Fortschritt einzelner Ziele (z. B. 3/5 Kills) steht nicht im Log.

## Spielmodus

Alle Sitzungen laufen über `gw-pve.escapefromtarkov.com` (244–1232 Requests pro Sitzung). Pro Sitzung gibt es
nur 2 `gw-pvp`-Requests (`/client/game/mode`, Modus-Abfrage). PvE und PvP haben getrennten Quest-Fortschritt.
Der Parser ermittelt den Modus pro Sitzung aus deren `backend_*.log`
(Mehrheit der `gw-pve`/`gw-pvp`-Hosts) und filtert nach dem in `config.json` gewählten Modus.

## Parser-Regeln

1. **Blöcke, nicht Regex über die ganze Datei.** An Kopfzeilen
   `^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d+\|.*\|Got notification \| (\w+)$` aufteilen, den Körper mit `json.loads` parsen.
   Schlägt das Parsen des **letzten** Blocks fehl, gilt er als unvollständig: Offset vor diesen Block setzen und beim
   nächsten Abgleich erneut lesen. Fehler in einem mittleren Block werden übersprungen und gezählt, nie fatal.
2. **Klassifizieren nur nach `message.type` + Suffix** (Tabelle oben). Unbekannte Kombinationen ignorieren.
3. **Sortierung:** `message.dt`, dann Sitzungsordner (Zeitstempel im Namen), dann Byte-Offset.
4. **Letzter Event gewinnt:** Je Quest zählt der Event mit dem größten Sortierschlüssel.
   10 → `active`, 12 → `done`, 11 → `failed`. Doppelte Events (gleiche Quest-ID + Typ + `dt`) sind harmlos.
5. **Inkrementell:** Je Datei Pfad, mtime, Größe und **Byte-Offset des letzten vollständig gelesenen Blocks** speichern.
   Ist die Datei gleich groß wie gespeichert: überspringen. Ist sie größer: ab Offset weiterlesen. Ist sie kleiner
   (rotiert/ersetzt): komplett neu lesen und die Events dieser Datei neu aufbauen.
6. **Rückwärts-Inferenz (wichtigste Regel für Lücken).** Jede Quest mit bekanntem Stand setzt voraus, dass ihre
   `taskRequirements` erfüllt waren, rekursiv. Abhängig von der Status-Liste der Anforderung (`app/quests.py: infer`):
   - genau `["complete"]` -> Vorgänger **erledigt (abgeleitet)**
   - enthält `"active"` (`["active"]`, `["active","complete"]`) -> Vorgänger **mindestens angenommen**, nie "wäre verfügbar"
   - `["complete","failed"]` -> Vorgänger **abgeschlossen** (erledigt oder fehlgeschlagen), nicht verfügbar
   - `["failed"]` -> Vorgänger **fehlgeschlagen**
   Abgeleitete Stände sind schwächer als echte Events und schwächer als Overrides. Bei widersprüchlicher Inferenz
   gewinnt der aussagekräftigere Zustand (erledigt > fehlgeschlagen > abgeschlossen > mindestens angenommen).
   **Grenze:** Die Inferenz erkennt nur Quests, die einen angenommenen Nachfolger im Log haben. Alte Quests am Ende
   einer Kette ohne Nachfolger im Log bleiben unsichtbar und erscheinen als "wäre verfügbar" (siehe README/M3).
7. **Rangfolge der Quellen:** manueller Override (`profile.json`) > echtes Log-Event > Rückwärts-Inferenz > berechnet.
   **Ausnahme:** Jeder Override trägt den Zeitpunkt `ts` seiner Markierung. Ein Log-Event mit `dt > ts` ist neuer und
   löst den Override ab (typisch: "Ziel erfüllt" per Klick im Raid, danach die Abgabe beim Händler). Der Abgleich ändert
   `profile.json` dabei nie. Overrides ohne `ts` gelten immer.
8. **Unbekannte Quest-IDs** (nicht im API-Cache) werden als „unbekannte Quest `<id>`" angezeigt, nicht verworfen.
   Auffällig: `<quest id>`, `<quest id>` sehen nach neuen Quests aus. In M2 gegen tarkov.dev prüfen.

## Persönliche Dateien

Alles Persönliche liegt in `user/` (wird beim ersten Start angelegt, gehört nicht in die weitergegebene ZIP):
`config.json`, `profile.json` (Overrides), `log_cache.json` (geparste Events, ohne Account-Daten).

## Anonymisierte Beispiele

Account-ID (`aid`, `from`), `_id` von Mitgliedern, `eventId`, `requestId` und Item-/Stash-`_id`s werden vor dem Speichern
von Fixtures durch `<…>` ersetzt. Quest-IDs, Händler-IDs und `_tpl` sind öffentliche Spieldaten und bleiben stehen.

Quest angenommen:

```
2025-03-13 20:10:41.870|1.3.5.1.49322|Info|push-notifications|Got notification | ChatMessageReceived
{ "type": "new_message", "eventId": "<EVENT_ID>", "dialogId": "5a7c2eca46aef81a7ca2145d",
  "message": { "_id": "<MSG_ID>", "uid": "5a7c2eca46aef81a7ca2145d", "type": 10, "dt": 1741786641,
    "text": "quest started", "templateId": "5ac346a886f7744e1b083d67 description" } }
```

Quest abgegeben:

```
2025-03-12 20:58:05.494|1.3.5.1.49322|Info|push-notifications|Got notification | ChatMessageReceived
{ "type": "new_message", "eventId": "<EVENT_ID>", "dialogId": "5a7c2eca46aef81a7ca2145d",
  "message": { "_id": "<MSG_ID>", "uid": "5a7c2eca46aef81a7ca2145d", "type": 12, "dt": 1741699483,
    "text": "quest started", "templateId": "5ac346a886f7744e1b083d67 successMessageText",
    "items": { "stash": "<STASH_ID>", "data": [ { "_id": "<ITEM_ID>", "_tpl": "5449016a4bdc2d6f028b456f",
      "upd": { "StackObjectsCount": 174075 }, "parentId": "<STASH_ID>", "slotId": "main" } ] } } }
```

(Die Zeile `dt` im ersten Beispiel ist ein konstruierter Wert, im zweiten stammt `dt` aus dem echten Log. Beide Beispiele
sind gekürzt.)
