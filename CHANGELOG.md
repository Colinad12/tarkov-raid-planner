# Changelog

All notable changes to this project are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), versions follow [Semantic Versioning](https://semver.org/).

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
