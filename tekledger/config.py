"""Settings file location: %APPDATA%\\TekTribe\\TekLedger\\config.json. Never beside the app, never online.
The look (theme, font, text size, scale, colours) lives next to it in appearance.json (the glass kit's file).

Upgrading from TekTribe Ledger 0.2 (settings in %APPDATA%\\TekTribe\\Ledger) or TekTribe Tomes 0.1
(%APPDATA%\\TekTribe\\Tomes): the first time TekLedger has no settings file of its own, the newest old one is read
once to seed it. Old files are only ever read, never changed or deleted.

Tests point TEKLEDGER_CONFIG at a temporary file; with that set, only TEKLEDGER_LEGACY_CONFIG counts as an old
file, so a test run can never pick up the real user's settings."""
from __future__ import annotations

import json
import os

LEGACY_KEYS = {"default_tomes": "default_ledger", "recent_tomes": "recent_ledgers"}


def _appdata() -> str:
    return os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")


def config_path() -> str:
    override = os.environ.get("TEKLEDGER_CONFIG")
    if override:
        return override
    return os.path.join(_appdata(), "TekTribe", "TekLedger", "config.json")


def config_dir() -> str:
    return os.path.dirname(config_path())


def legacy_config_paths() -> list[str]:
    """Where older versions kept their settings, newest first."""
    override = os.environ.get("TEKLEDGER_LEGACY_CONFIG")
    if override is not None:
        return [override] if override else []
    if os.environ.get("TEKLEDGER_CONFIG"):
        return []
    return [os.path.join(_appdata(), "TekTribe", "Ledger", "config.json"),     # TekTribe Ledger 0.2
            os.path.join(_appdata(), "TekTribe", "Tomes", "config.json")]      # TekTribe Tomes 0.1


def default_ledger_folder() -> str:
    """Where a new ledger is suggested: Documents\\TekTribe Ledger if it is already there (0.2 put ledgers in it),
    else Documents\\TekLedger."""
    home = os.path.expanduser("~")
    docs = os.path.join(home, "Documents")
    base = docs if os.path.isdir(docs) else home
    old = os.path.join(base, "TekTribe Ledger")
    return old if os.path.isdir(old) else os.path.join(base, "TekLedger")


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


def legacy() -> dict:
    """The newest old settings file's contents, or {} (none, broken, or TekLedger already has its own)."""
    if os.path.exists(config_path()):
        return {}
    for path in legacy_config_paths():
        old = _read(path) if os.path.isfile(path) else None
        if old is not None:
            return migrate_legacy(old)
    return {}


def load() -> dict:
    data = _read(config_path())
    if data is not None:
        return migrate_legacy(data)
    seeded = legacy()
    if seeded:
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
