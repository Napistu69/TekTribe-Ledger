"""Settings file location: %APPDATA%\\TekTribe\\Ledger\\config.json. Never beside the app, never online.

Before 0.2.0 the app was called TekTribe Tomes and kept its settings in %APPDATA%\\TekTribe\\Tomes. The first
time the new settings file is missing, the old one is read once to seed it. The old file is never changed or
deleted."""
from __future__ import annotations

import json
import os

LEGACY_KEYS = {"default_tomes": "default_ledger", "recent_tomes": "recent_ledgers"}


def _appdata() -> str:
    return os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")


def config_path() -> str:
    override = os.environ.get("TEKTRIBE_LEDGER_CONFIG")
    if override:
        return override
    return os.path.join(_appdata(), "TekTribe", "Ledger", "config.json")


def legacy_config_path() -> str | None:
    """Where 0.1.x kept its settings. With a test/override config path, only an explicit legacy override counts,
    so a test run can never pick up the real user's settings."""
    override = os.environ.get("TEKTRIBE_LEDGER_LEGACY_CONFIG")
    if override:
        return override
    if os.environ.get("TEKTRIBE_LEDGER_CONFIG"):
        return None
    return os.path.join(_appdata(), "TekTribe", "Tomes", "config.json")


def default_ledger_folder() -> str:
    """Documents\\TekTribe Ledger: where the first ledger file is suggested."""
    home = os.path.expanduser("~")
    docs = os.path.join(home, "Documents")
    return os.path.join(docs if os.path.isdir(docs) else home, "TekTribe Ledger")


def _read(path: str) -> dict | None:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def migrate_legacy(data: dict) -> dict:
    """0.1.x setting names to the new ones (only where the new name isn't set already)."""
    out = dict(data)
    for old, new in LEGACY_KEYS.items():
        if old in out:
            value = out.pop(old)
            out.setdefault(new, value)
    return out


def load() -> dict:
    data = _read(config_path())
    if data is not None:
        return migrate_legacy(data)
    legacy = legacy_config_path()
    old = _read(legacy) if legacy and os.path.isfile(legacy) else None
    if old is None:
        return {}
    seeded = migrate_legacy(old)
    try:
        save(seeded)                 # seed once; the old file stays exactly as it was
    except OSError:
        pass
    return seeded


def save(data: dict) -> None:
    path = config_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
    os.replace(tmp, path)
