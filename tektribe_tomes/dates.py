"""Dates are stored as ISO text (YYYY-MM-DD), which sorts and compares correctly in SQLite."""
from __future__ import annotations

import datetime as dt

DATE_ORDERS = ("YMD", "MDY", "DMY")


class DateError(ValueError):
    pass


def today() -> str:
    return dt.date.today().isoformat()


def parse_date(text: str, order: str = "YMD") -> str:
    """Accepts 2026-12-06, 2026/12/6 and 'today'. With order MDY or DMY also 12/6/2026 or 6.12.2026."""
    s = str(text).strip().lower()
    if s in ("today", "t", ""):
        if s == "":
            raise DateError("Please type a date, like 2026-12-06.")
        return today()
    for sep in ("/", ".", " "):
        s = s.replace(sep, "-")
    parts = [p for p in s.split("-") if p]
    try:
        nums = [int(p) for p in parts]
    except ValueError:
        raise DateError(f"\u201c{text}\u201d isn't a date. Use year-month-day, like 2026-12-06.") from None
    if len(nums) != 3:
        raise DateError(f"\u201c{text}\u201d isn't a date. Use year-month-day, like 2026-12-06.")
    if len(parts[0]) == 4:
        y, m, d = nums
    elif order == "MDY":
        m, d, y = nums
    elif order == "DMY":
        d, m, y = nums
    else:
        raise DateError(f"\u201c{text}\u201d isn't a date. Use year-month-day, like 2026-12-06.")
    if y < 100:
        y += 2000
    try:
        return dt.date(y, m, d).isoformat()
    except ValueError:
        raise DateError(f"\u201c{text}\u201d isn't a real date.") from None


def month_range(iso: str | None = None) -> tuple[str, str]:
    d = dt.date.fromisoformat(iso) if iso else dt.date.today()
    first = d.replace(day=1)
    nxt = (first + dt.timedelta(days=32)).replace(day=1)
    return first.isoformat(), (nxt - dt.timedelta(days=1)).isoformat()


def last_month_range(iso: str | None = None) -> tuple[str, str]:
    d = dt.date.fromisoformat(iso) if iso else dt.date.today()
    last = d.replace(day=1) - dt.timedelta(days=1)
    return month_range(last.isoformat())


def year_range(iso: str | None = None) -> tuple[str, str]:
    d = dt.date.fromisoformat(iso) if iso else dt.date.today()
    return f"{d.year}-01-01", f"{d.year}-12-31"


PRESETS = ("This month", "Last month", "This year", "Everything", "Custom")
ALL_TIME = ("0001-01-01", "9999-12-31")


def preset_range(name: str, iso: str | None = None) -> tuple[str, str]:
    return {"This month": month_range, "Last month": last_month_range, "This year": year_range}.get(
        name, lambda _=None: ALL_TIME)(iso)
