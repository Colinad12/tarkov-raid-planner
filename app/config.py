"""config.json in the user folder and the search for the Tarkov log folder.

Everything personal (config.json, profile.json, log_cache.json) lives in user/ and is created on the first
start. user/ does not belong into the zip you hand on.
"""
import json
import os
import string

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
USER_DIR = os.path.join(ROOT, "user")
DATA_DIR = os.path.join(ROOT, "data")
CONFIG_PATH = os.path.join(USER_DIR, "config.json")
DEFAULTS = {"log_dir": None, "mode": "pve", "lang": "en", "pmc_level": None, "faction": None}

# Relative to every drive. Breaks first when the installer or paths change.
_CANDIDATES = [
    r"Battlestate Games\Escape from Tarkov\Logs",
    r"Battlestate Games\EFT\Logs",
    r"Games\Battlestate Games\Escape from Tarkov\Logs",
    r"Program Files (x86)\Steam\steamapps\common\Escape from Tarkov\build\Logs",
]


def user_path(name):
    return os.path.join(USER_DIR, name)


def load(path=CONFIG_PATH):
    config = dict(DEFAULTS)
    try:
        with open(path, encoding="utf-8") as handle:
            config.update(json.load(handle))
    except (OSError, ValueError):
        pass
    return config


def save(config, path=CONFIG_PATH):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(config, handle, indent=2)


def find_log_dir():
    for letter in string.ascii_uppercase:
        for candidate in _CANDIDATES:
            path = f"{letter}:\\{candidate}"
            if os.path.isdir(path):
                return path
    return None
