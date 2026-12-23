# Changelog

All notable changes to this project are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), versions follow [Semantic Versioning](https://semver.org/).

## [1.6.1] - 2026-12-23

### Fixed
- **Packing list counted too little.** Items you plant or use up were counted with the maximum of all objectives, so three
  objectives "plant a WI-FI Camera" (The Walls Have Eyes) gave "1×". They now add up (3×), also across quests. Only things
  that are not used up (keys, markers such as the MS2000) stay at one. The quest cards were already right.
## [1.6.0] - 2026-12-22

### Changed
- Better route planning. Instead of a plain nearest-neighbour walk the planner builds several start routes (also from the
  extract backwards and by cheapest insertion) and improves them (2-opt, Or-opt, best place for stops with several
  possible places). On the real maps with all quests selected the routes are about 23% shorter (Woods 31%, Interchange 28%,
  Lighthouse 28%); on small test cases the result is the exact optimum. It takes at most about 0.25 s for 80 stops.

## [1.5.0] - 2026-12-22

### Added
- Route mode: the list of quests in the plan. A click on a quest shows its objectives and the guide images of the Tarkov
  wiki (map, "Spot 1", ...) as a visual help, a click on an image shows it large. The images come from the wiki's public
  API and are kept in memory for the run. The wiki page itself cannot be embedded (the site refuses it), so there is a link.

### Changed
- The packing list is no longer shown in route mode (it is still in the planning view).

## [1.4.1] - 2026-12-22

### Fixed
- After an update the planner now really starts again by itself (the restart helper was started with a command line that
  `cmd` did not understand).

## [1.4.0] - 2026-12-22

### Added
- Auto update: at every start the planner checks the GitHub releases and installs a newer version by itself (settings and
  game data are kept, the planner restarts). Can be switched off in Settings, then a banner offers the update. A
  "Check for updates now" button is in Settings.
- BTR quests: objectives of BTR driver quests (and objectives that mention the BTR) are no route stops any more. They are
  listed as "No fixed location (not in the route)" and shown as dashed **B** markers on the map, without a route line.

### Changed
- `start.bat` checks for Python in more places (portable copy, `py` launcher, PATH, usual install folders) and keeps the
  portable Python in `%LOCALAPPDATA%\TarkovRaidPlanner\python`, so a new planner version no longer needs a new download.
- The search bar no longer overlaps the "selected" bar.

## [1.3.0] - 2026-12-22

### Added
- A search bar above the quest list. It searches the quests of every map and every state (also done, failed or locked
  ones) by quest name or trader, shows the state and the map, and the usual actions and selection work on the results.

### Fixed
- Folding sections (Any location, the ⋯ menu of a quest, item alternatives, objectives, packing list) no longer snap
  shut when you tick a quest.

## [1.2.0] - 2026-12-22

### Added
- A "Story line" tab next to "Trader quests": quests that depend on story progress (or a trader loyalty level) are listed
  there instead of in a collapsed group. The story characters' own quests are not in the public game data and cannot be shown.

## [1.1.1] - 2026-12-22

### Fixed
- The map preview is limited to about 70% of the window height, so tall maps like Streets of Tarkov no longer blow up the column.

## [1.1.0] - 2026-12-22

### Changed
- The PMC level is no longer saved. It is asked at every start of the planner and only lives in memory during that run,
  so the quest lists always match your current level. An old level in `user/config.json` is ignored.
- Ticked quests, stops and packing list start fresh at every start of the planner and whenever you choose another map.
  The quest status itself is read from the log every time a map is loaded.

### Fixed
- Failed download responses are closed properly.

## [1.0.1] - 2026-12-22

### Added
- Much better search for the log folder: it asks the Windows program list and Steam (all libraries, `libraryfolders.vdf`)
  where the game is installed, checks the usual folders of every fixed drive and the AppData folders, and recognises a log
  folder by its content. Works for the Steam version. All folders found are offered in the setup window.
- A game folder is accepted as well: the `Logs` folder below it is used.

### Changed
- Downloads are retried (three attempts) and failures name the server and what to do (short outage, VPN, proxy, antivirus).
  Existing data is never touched by a failed update. Problems with the map images alone are shown as a warning.
- The console window names unexpected errors (`Error while handling ...`) so they can be reported.

### Fixed
- A few leftover German texts in code comments and test messages.

## [1.0.0] - 2026-12-22

First release that is ready to share.

### Added
- GitHub setup: automatic tests on Windows with Python 3.9 to 3.13, automatic release zip on every version tag.
- `CHANGELOG.md`, `LICENSE`, download and development notes in the README.
- Version label next to the title (`v1.0.0 2026-12-22`, or `dev` when run from the repository).

### Changed
- Release zip names now carry the version (`tarkov-raid-planner-v1.0.0.zip`).

## [0.5.0] - 2026-12-22

### Added
- README with privacy and license notes, version label, tests for the port fallback and for Python 3.9 compatibility.
- `tools/make-zip.ps1` builds the zip for friends from the latest commit, keeps only the newest one and checks it for leaks.
- Tested from a path with spaces and umlauts, with the bundled portable Python and with an empty `data/` folder.

## [0.4.0] - 2026-12-22

### Added
- Map view with numbered markers, route from a spawn area to an extract (nearest neighbour), drag and drop ordering,
  zoom and pan, extract conditions, standalone HTML export.
- Route mode: large map with the stops, progress and packing list at the side.
- Quests follow the game's quest location, "any location" marks, "Done" buttons, select all / deselect all per list.
- Quests that need story or trader progress are listed as "probably not available yet".
- Everything in English (interface, game data, code, docs).

### Fixed
- `start.bat` crashed at once because of a parenthesis in an `echo` inside a block.
- English translation file was skipped when English was the chosen language.

## [0.3.0] - 2026-12-22

### Added
- Local web interface and server (loopback only, host and origin checks), first-run setup, log sync on every map change,
  `start.bat` with optional portable Python download.

## [0.2.0] - 2026-12-22

### Added
- Game data cache from `json.tarkov.dev` (the GraphQL API is retired), quest graph with backward inference, availability
  rules, manual overrides, items per quest and a combined packing list.

## [0.1.0] - 2026-12-22

### Added
- Incremental parser for the `push-notifications` logs of Escape from Tarkov (quest accepted / handed in / failed).
