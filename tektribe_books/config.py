"""Settings file location: %APPDATA%\\TekTribe\\Books\\config.json. Never beside the app, never online."""
from __future__ import annotations

import json
import os


def config_path() -> str:
    override = os.environ.get("TEKTRIBE_BOOKS_CONFIG")
    if override:
        return override
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "TekTribe", "Books", "config.json")


def default_books_folder() -> str:
    """Documents\\TekTribe Books: where the first books file is suggested."""
    home = os.path.expanduser("~")
    docs = os.path.join(home, "Documents")
    return os.path.join(docs if os.path.isdir(docs) else home, "TekTribe Books")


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
