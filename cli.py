"""Kommandozeile für Log-Stand, Datenabruf und Quest-/Item-Auswertung (M1 + M2).

  python cli.py status                    Quest-Status aus den Logs
  python cli.py update                    Spieldaten von tarkov.dev holen (data/cache.json)
  python cli.py maps                      Kartenauswahl
  python cli.py map customs               Quests für eine Karte (aktiv / verfügbar)
  python cli.py plan customs [QUEST-ID..] Items je Quest und Packliste (ohne IDs: alle aktiven)
  python cli.py set QUEST-ID done|active|failed|clear
  python cli.py preds QUEST-ID            alle Vorgänger als erledigt markieren (Override, rücknehmbar)
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from app import config, logparser, needs, profile, quests, tarkovdata  # noqa: E402

TRADERS = {
    "54cb50c76803fa8b248b4571": "Prapor",
    "54cb57776803fa99248b456e": "Therapist",
    "58330581ace78e27b8b10cee": "Skier",
    "5935c25fb3acc3127c3d8cd9": "Peacekeeper",
    "5a7c2eca46aef81a7ca2145d": "Mechanic",
    "5ac3b934156ae10c4430e83c": "Ragman",
    "5c0647fdd443bc2504c2d371": "Jaeger",
}
LABELS = {"started": "Angenommen", "done": "Abgegeben", "failed": "Fehlgeschlagen"}
SOURCE_MARK = {"log": "", "override": " [manuell]", "inferred": " [abgeleitet]", "computed": ""}
CACHE_PATH = os.path.join(config.DATA_DIR, "cache.json")
PROFILE_PATH = config.user_path("profile.json")


def sync_logs(cfg, args):
    log_dir = args.log_dir or cfg["log_dir"] or config.find_log_dir()
    if not log_dir or not os.path.isdir(log_dir):
        sys.exit("Logordner nicht gefunden. Mit --log-dir PFAD angeben.")
    started = time.perf_counter()
    cache, stats = logparser.sync(log_dir, config.user_path("log_cache.json"))
    stand = logparser.log_stand(cache)
    stand_text = time.strftime("%d.%m. %H:%M", time.localtime(stand)) if stand else "-"
    print(f"Log-Stand: {stand_text} | Modus: {args.mode or cfg['mode']} | {stats['files']} Dateien "
          f"({stats['read']} neu gelesen, {stats['new_events']} neue Events, "
          f"{stats['skipped_blocks']} defekte Blöcke) | {time.perf_counter() - started:.2f} s")
    return cache


def load_catalog():
    if not os.path.exists(CACHE_PATH):
        sys.exit("Keine Spieldaten gefunden. Zuerst: python cli.py update")
    return quests.Catalog(tarkovdata.load(CACHE_PATH))


def world(cfg, args, quiet=False):
    """Log abgleichen, Katalog laden, Stände berechnen und Quests klassifizieren."""
    mode = args.mode or cfg["mode"]
    cache = sync_logs(cfg, args)
    catalog = load_catalog()
    log_status = logparser.derive_status(cache, mode)
    overrides = profile.load(PROFILE_PATH)["overrides"]
    states = quests.infer(catalog, quests.known_states(log_status, overrides))
    level = args.level if args.level is not None else cfg["pmc_level"]
    faction = args.faction or cfg["faction"]
    if level is None and not quiet:
        print("Hinweis: PMC-Level unbekannt (--level oder user/config.json), Level-Filter ist aus.")
    return catalog, log_status, states, quests.classify(catalog, states, level, faction)


def quest_line(catalog, task, info):
    trader = catalog.traders.get(task["trader"], {}).get("name", "?")
    ready = " [Ziel erfüllt]" if info.get("ready") else ""
    return f"  {task['name']:<42} {trader:<12} Lvl {task.get('minPlayerLevel', 0):<3}{SOURCE_MARK[info['source']]}{ready}"


def cmd_status(cfg, args):
    cache = sync_logs(cfg, args)
    status = logparser.derive_status(cache, args.mode or cfg["mode"])
    names = {}
    if os.path.exists(CACHE_PATH):
        names = {tid: t["name"] for tid, t in tarkovdata.load(CACHE_PATH)["tasks"].items()}
    for kind in ("started", "done", "failed"):
        rows = sorted((names.get(q, f"unbekannte Quest {q}"), v["dt"], v["trader"])
                      for q, v in status.items() if v["status"] == kind)
        print(f"\n{LABELS[kind]} ({len(rows)})")
        for name, dt, trader in rows:
            print(f"  {name:<46} {TRADERS.get(trader, '?'):<12} {time.strftime('%d.%m. %H:%M', time.localtime(dt))}")


def cmd_update(cfg, args):
    mode = args.mode or cfg["mode"]
    print(f"Hole Daten ({mode}, {cfg['lang']}) von {tarkovdata.BASE} ...")
    started = time.perf_counter()
    cache = tarkovdata.update(CACHE_PATH, mode, cfg["lang"], maps_dir=os.path.join(config.DATA_DIR, "maps"))
    size = os.path.getsize(CACHE_PATH) / 1024 / 1024
    print(f"Fertig in {time.perf_counter() - started:.1f} s: {len(cache['tasks'])} Quests, {len(cache['maps'])} Karten, "
          f"{len(cache['items'])} Items, data/cache.json = {size:.1f} MB")


def cmd_maps(cfg, args):
    catalog = load_catalog()
    for key, name in catalog.map_choices():
        print(f"  {key:<20} {name:<22} {len(catalog.tasks_on(key))} Quests")
    print(f"  {'(ohne Karte)':<20} {'':<22} {len(catalog.tasks_anywhere())} Quests")


def cmd_map(cfg, args):
    catalog, log_status, states, info = world(cfg, args)
    if args.group not in dict(catalog.map_choices()):
        sys.exit(f"Unbekannte Karte. Mit 'python cli.py maps' siehst du die Auswahl.")
    tasks = catalog.tasks_on(args.group)
    unknown = [q for q in log_status if q not in catalog.tasks]
    print(f"\n== {catalog.group_names[args.group]} ==")
    for category, title in (("active", "Aktiv angenommen"), ("available", "Wäre verfügbar")):
        rows = sorted((t for t in tasks if info[t["id"]]["category"] == category), key=lambda t: (t["trader"], t["name"]))
        print(f"\n{title} ({len(rows)})")
        for task in rows:
            print(quest_line(catalog, task, info[task["id"]]))
    rest = {}
    for task in tasks:
        rest[info[task["id"]]["category"]] = rest.get(info[task["id"]]["category"], 0) + 1
    print("\nAusgeblendet:", ", ".join(f"{n}× {k}" for k, n in sorted(rest.items()) if k not in ("active", "available")) or "-")
    for quest in unknown:
        print(f"Hinweis: unbekannte Quest {quest} (nicht in den Spieldaten)")


def cmd_plan(cfg, args):
    catalog, _, states, info = world(cfg, args, quiet=True)
    # Standardauswahl: nur sicher aktive Quests (Log oder Override), keine abgeleiteten und keine mit erfülltem Ziel.
    tasks = [catalog.tasks[q] for q in args.quests] if args.quests else [
        t for t in catalog.tasks_on(args.group)
        if info[t["id"]]["category"] == "active" and info[t["id"]]["source"] in ("log", "override")
        and not info[t["id"]].get("ready")]
    plan = {t["id"]: needs.needs_for_task(catalog, t, args.group) for t in tasks}
    access = needs.map_access(catalog, args.group)
    if access["keys"]:
        plan["_map"] = access
    print(f"\n== Planung {catalog.group_names.get(args.group, args.group)}: {len(tasks)} Quests ==")
    headings = (("keys", "Schlüssel"), ("bring", "Mitbringen"), ("find", "Im Raid finden"),
                ("handin", "Beim Händler"), ("notes", "Waffen/Hinweise"))
    if access["keys"]:
        print("\nKartenzugang: " + needs.describe(catalog, access["keys"][0]["alts"]))
    for task in tasks:
        print(f"\n{task['name']}")
        for section, title in headings:
            for need in plan[task["id"]][section]:  # "Beim Händler": kein Raid nötig, nur zur Info
                count = f"{need['count']}× " if need["count"] > 1 else ""
                fir = " (FiR)" if need["fir"] else ""
                what = need["text"] if section == "notes" else needs.describe(catalog, need["alts"])
                print(f"  {title:<16} {count}{what}{fir}")
    print("\n-- Packliste --")
    for row in needs.packing_list(catalog, plan):
        title = dict(headings)[row["section"]]
        print(f"  [ ] {title:<14} {row['count']}× {needs.describe(catalog, row['alts'])}{' (FiR)' if row['fir'] else ''}")


def cmd_set(cfg, args):
    data = profile.load(PROFILE_PATH)
    if args.state == "clear":
        profile.clear_override(data, args.quest)
    else:
        profile.set_override(data, args.quest, args.state)
    profile.save(PROFILE_PATH, data)
    print("Gespeichert.")


def cmd_preds(cfg, args):
    catalog = load_catalog()
    data = profile.load(PROFILE_PATH)
    marked = profile.mark_predecessors_done(data, catalog, args.quest)
    profile.save(PROFILE_PATH, data)
    print(f"{len(marked)} Vorgänger als erledigt markiert (rücknehmbar über via={args.quest}).")


def main():
    parser = argparse.ArgumentParser(description="Tarkov-Raid-Planer (CLI)")
    parser.add_argument("--log-dir")
    parser.add_argument("--mode", choices=["pve", "pvp"])
    parser.add_argument("--level", type=int)
    parser.add_argument("--faction", choices=["USEC", "BEAR"])
    sub = parser.add_subparsers(dest="command")
    for name, func in (("status", cmd_status), ("update", cmd_update), ("maps", cmd_maps)):
        sub.add_parser(name).set_defaults(func=func)
    sub.add_parser("map").set_defaults(func=cmd_map)
    sub.choices["map"].add_argument("group")
    plan = sub.add_parser("plan")
    plan.set_defaults(func=cmd_plan)
    plan.add_argument("group")
    plan.add_argument("quests", nargs="*")
    setter = sub.add_parser("set")
    setter.set_defaults(func=cmd_set)
    setter.add_argument("quest")
    setter.add_argument("state", choices=[*profile.STATES, "clear"])
    preds = sub.add_parser("preds")
    preds.set_defaults(func=cmd_preds)
    preds.add_argument("quest")
    args = parser.parse_args()
    args.func = getattr(args, "func", cmd_status)
    args.func(config.load(), args)


if __name__ == "__main__":
    main()
