"""User settings: shop details for invoices, money format, ledger files, updates.

The look (theme, font, text size, screen scale, custom colours) lives in appearance.json and is handled by the
glass kit. TekTribe Ledger 0.2 kept font, text size and scale here; legacy_look() hands those over once (see
gui/app.py). Its old colour themes are not carried over: TekLedger starts on TekTribe Ember."""
from __future__ import annotations

import os
from dataclasses import asdict, dataclass, field, fields

from . import config, is_ledger_path
from .pdf import PAPER, Shop

RECENT_MAX = 8
SUGGESTED_PAYMENT_NOTE = "No card fees here: pay by cash or card, same price."
LOOK_KEYS = ("font_family", "font_size", "ui_scale")      # what an old TekTribe Ledger config may hand over


@dataclass
class Settings:
    # shop details printed on invoices
    shop_name: str = ""
    shop_address: str = ""
    shop_phone: str = ""
    shop_email: str = ""
    shop_extra: str = ""
    invoice_footer: str = "Thank you for supporting your local market."
    logo_path: str = ""
    payment_note: str = ""            # default "no card fee" / cash-friendly note for new invoices
    currency: str = "$"
    paper: str = "Letter"
    default_tax: str = "0"
    # ledger files
    default_ledger: str = ""          # opened at start (the first ledger you open becomes it)
    open_default_on_start: bool = True
    recent_ledgers: list = field(default_factory=list)
    # updates: off unless you switch it on
    check_updates_on_start: bool = False
    window_zoomed: bool = False

    def shop(self) -> Shop:
        return Shop(self.shop_name, self.shop_address, self.shop_phone, self.shop_email, self.shop_extra,
                    self.invoice_footer, self.logo_path, self.currency, self.paper)

    def to_dict(self) -> dict:
        return asdict(self)

    def copy(self) -> "Settings":
        return Settings.from_dict(self.to_dict())

    @classmethod
    def from_dict(cls, raw: dict | None) -> "Settings":
        """Tolerant: a wrong type falls back to the default for that one setting. Old look keys are ignored."""
        raw = config.migrate_legacy(raw) if isinstance(raw, dict) else {}   # 0.1.x key names still work
        s = cls()
        for f in fields(cls):
            if f.name not in raw:
                continue
            v, default = raw[f.name], getattr(s, f.name)
            if isinstance(default, bool):
                ok = isinstance(v, bool)
            elif isinstance(default, list):
                ok = isinstance(v, list)
            else:
                ok = isinstance(v, str)
            if ok:
                setattr(s, f.name, v)
        if s.paper not in PAPER:
            s.paper = "Letter"
        s.currency = s.currency[:4]
        # only .tekledger files are ledgers: any other path (say a .tektomes from 0.1) is dropped, never opened
        s.recent_ledgers = [p for p in s.recent_ledgers if isinstance(p, str) and is_ledger_path(p)][:RECENT_MAX]
        if s.default_ledger and not is_ledger_path(s.default_ledger):
            s.default_ledger = ""
        return s

    @classmethod
    def load(cls) -> "Settings":
        return cls.from_dict(config.load())

    def save(self) -> None:
        config.save(self.to_dict())

    def remember_ledger(self, path: str) -> None:
        path = os.path.abspath(path)
        self.recent_ledgers = [path] + [p for p in self.recent_ledgers if os.path.abspath(p) != path]
        self.recent_ledgers = self.recent_ledgers[:RECENT_MAX]


def legacy_look() -> dict:
    """Font, text size and screen scale from an old TekTribe Ledger config, for appearance.json. {} if none.
    Reads TekLedger's own config.json too, because the first load seeds it with the old file's contents."""
    raw = config.legacy() or config.load()
    return {k: raw[k] for k in LOOK_KEYS if k in raw}
