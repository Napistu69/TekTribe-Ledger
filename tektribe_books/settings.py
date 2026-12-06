"""User settings (shop details for invoices, money format, look, default books file)."""
from __future__ import annotations

import os
from dataclasses import asdict, dataclass, field, fields

from . import config, theme
from .pdf import PAPER, Shop
from .scaling import UI_SCALE_CHOICES, UI_SCALE_MAX

FONT_SIZE_MIN, FONT_SIZE_MAX, FONT_SIZE_DEFAULT = 8, 24, 10
RECENT_MAX = 8
SUGGESTED_PAYMENT_NOTE = "No card fees here: pay by cash or card, same price."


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
    # books files
    default_books: str = ""
    recent_books: list = field(default_factory=list)
    # look
    theme: str = theme.DEFAULT_THEME
    font_family: str = ""             # "" = automatic (Segoe UI on Windows)
    font_size: int = FONT_SIZE_DEFAULT
    ui_scale: int = 0                 # 0 = Auto (follow Windows), else 100..200 percent
    # updates: off unless you switch it on
    check_updates_on_start: bool = False
    geometry: str = ""

    def shop(self) -> Shop:
        return Shop(self.shop_name, self.shop_address, self.shop_phone, self.shop_email, self.shop_extra,
                    self.invoice_footer, self.logo_path, self.currency, self.paper)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict | None) -> "Settings":
        raw = raw if isinstance(raw, dict) else {}
        s = cls()
        for f in fields(cls):
            if f.name not in raw:
                continue
            v, default = raw[f.name], getattr(s, f.name)
            if isinstance(default, bool):
                ok = isinstance(v, bool)
            elif isinstance(default, int):
                ok = isinstance(v, int) and not isinstance(v, bool)
            elif isinstance(default, list):
                ok = isinstance(v, list)
            else:
                ok = isinstance(v, str)
            if ok:
                setattr(s, f.name, v)
        s.font_size = min(FONT_SIZE_MAX, max(FONT_SIZE_MIN, s.font_size))
        if s.ui_scale and s.ui_scale not in UI_SCALE_CHOICES:
            s.ui_scale = min(UI_SCALE_MAX, max(100, s.ui_scale)) // 25 * 25
        if s.theme not in theme.PRESETS:
            s.theme = theme.DEFAULT_THEME
        if s.paper not in PAPER:
            s.paper = "Letter"
        s.currency = s.currency[:4]
        s.recent_books = [p for p in s.recent_books if isinstance(p, str) and p][:RECENT_MAX]
        return s

    @classmethod
    def load(cls) -> "Settings":
        return cls.from_dict(config.load())

    def save(self) -> None:
        config.save(self.to_dict())

    def remember_books(self, path: str) -> None:
        path = os.path.abspath(path)
        self.recent_books = [path] + [p for p in self.recent_books if os.path.abspath(p) != path]
        self.recent_books = self.recent_books[:RECENT_MAX]

    @staticmethod
    def scale_label(percent: int) -> str:
        return "Auto (follow Windows)" if not percent else f"{percent}%"

    @staticmethod
    def scale_choices() -> list[str]:
        return [Settings.scale_label(0)] + [Settings.scale_label(p) for p in UI_SCALE_CHOICES]

    @staticmethod
    def parse_scale(label: str) -> int:
        try:
            return int(label.rstrip("%"))
        except ValueError:
            return 0
