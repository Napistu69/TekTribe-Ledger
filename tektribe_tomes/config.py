"""Settings file location: %APPDATA%\\TekTribe\\Tomes\\config.json. Never beside the app, never online."""
from __future__ import annotations

import json
import os


def config_path() -> str:
    override = os.environ.get("TEKTRIBE_TOMES_CONFIG")
    if override:
        return override
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "TekTribe", "Tomes", "config.json")


def default_tomes_folder() -> str:
    """Documents\\TekTribe Tomes: where the first tomes file is suggested."""
    home = os.path.expanduser("~")
    docs = os.path.join(home, "Documents")
    return os.path.join(docs if os.path.isdir(docs) else home, "TekTribe Tomes")


def load() -> dict:
    try:
        with open(config_path(), "r", encoding="utf-8") as fh:
            data = json.load(fh)
            return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save(data: dict) -> None:
    path = config_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
    os.replace(tmp, path)
