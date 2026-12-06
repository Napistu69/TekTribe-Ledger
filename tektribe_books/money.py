"""Money as whole cents (int). Never float.

Typed amounts are parsed exactly (Decimal), quantities and rates may have decimals, and every product is
rounded once, half away from zero, back to whole cents.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

MAX_CENTS = 10**13          # 100 billion: far above any shop's need, still exact everywhere


class MoneyError(ValueError):
    """A typed amount the app can't accept. The message is written for the shopkeeper."""


def _clean(text: str, symbol: str = "") -> str:
    s = str(text).strip()
    if symbol:
        s = s.replace(symbol, "")
    for ch in ("$", "€", "£", "¥", "₹", " ", "\u00a0", ","):
        s = s.replace(ch, "")
    return s


def to_decimal(text: str, places: int, what: str = "amount", symbol: str = "",
               allow_negative: bool = False) -> Decimal:
    s = _clean(text, symbol)
    neg = False
    if s.startswith("(") and s.endswith(")"):
        neg, s = True, s[1:-1]
    if not s:
        raise MoneyError(f"Please type an {what}.")
    try:
        d = Decimal(s)
    except InvalidOperation:
        raise MoneyError(f"\u201c{text}\u201d doesn't look like a number.") from None
    if not d.is_finite():
        raise MoneyError(f"\u201c{text}\u201d doesn't look like a number.")
    if neg:
        d = -d
    if d < 0 and not allow_negative:
        raise MoneyError(f"The {what} can't be below zero.")
    if -d.as_tuple().exponent > places and d != d.quantize(Decimal(1).scaleb(-places)):
        raise MoneyError(f"Use at most {places} decimal places for the {what}.")
    return d


def parse_money(text, symbol: str = "", allow_negative: bool = False, allow_zero: bool = False) -> int:
    """'1,234.50' -> 123450 cents. Refuses more than 2 decimals instead of silently rounding."""
    if isinstance(text, bool) or isinstance(text, float):
        raise TypeError("money is whole cents (int) or text, never float")
    if isinstance(text, int):
        cents = text
        if cents < 0 and not allow_negative:
            raise MoneyError("The amount can't be below zero.")
    else:
        cents = int(to_decimal(text, 2, "amount", symbol, allow_negative) * 100)
    if not allow_zero and cents == 0:
        raise MoneyError("The amount can't be zero.")
    if abs(cents) >= MAX_CENTS:
        raise MoneyError("That amount is too large.")
    return cents


def parse_qty(text) -> Decimal:
    """Quantity, up to 3 decimals (1.5 kg). Must be above zero."""
    d = to_decimal(text, 3, "quantity")
    if d == 0:
        raise MoneyError("The quantity can't be zero.")
    if d > 10**7:
        raise MoneyError("That quantity is too large.")
    return d


def parse_rate(text) -> Decimal:
    """Tax rate in percent, e.g. '8.875'. Blank means 0."""
    if str(text).strip() in ("", "0"):
        return Decimal(0)
    d = to_decimal(str(text).replace("%", ""), 4, "tax rate")
    if d > 100:
        raise MoneyError("The tax rate can't be over 100%.")
    return d


def round_cents(value: Decimal) -> int:
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def line_total(qty: Decimal, unit_cents: int) -> int:
    return round_cents(Decimal(qty) * unit_cents)


def tax_on(subtotal_cents: int, rate_percent: Decimal) -> int:
    return round_cents(Decimal(subtotal_cents) * Decimal(rate_percent) / 100)


def plain(cents: int) -> str:
    """'1234.50' for CSV and data entry fields: no symbol, no grouping, always 2 decimals."""
    sign = "-" if cents < 0 else ""
    c = abs(int(cents))
    return f"{sign}{c // 100}.{c % 100:02d}"


def fmt(cents: int, symbol: str = "$") -> str:
    """'$1,234.50' / '-$5.00' for the screen and PDFs."""
    sign = "-" if cents < 0 else ""
    c = abs(int(cents))
    return f"{sign}{symbol}{c // 100:,}.{c % 100:02d}"


def fmt_qty(q: Decimal) -> str:
    s = format(Decimal(q).normalize(), "f")
    return s
