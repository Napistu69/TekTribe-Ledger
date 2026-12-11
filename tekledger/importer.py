"""Bring data in from a plain CSV file (for example one you exported from another bookkeeping program).

Two steps: read_csv() shows the columns and first rows, then the shopkeeper maps each field to a column and
import_contacts() / import_money() checks every row first. Nothing is written unless every row is fine,
and then everything goes in as one change (all or nothing).
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field

from . import dates, money
from .db import Books, BooksError, Contact

CONTACT_FIELDS = ("name", "kind", "phone", "email", "address", "notes")
MONEY_FIELDS = ("date", "amount", "money_in", "money_out", "category", "who", "note")
FIELD_LABELS = {"name": "Name", "kind": "Customer or supplier", "phone": "Phone", "email": "Email",
                "address": "Address", "notes": "Notes", "date": "Date",
                "amount": "Amount (+ is money in, - is money out)", "money_in": "Money in column",
                "money_out": "Money out column", "category": "Category", "who": "Who it's with", "note": "Note"}
GUESSES = {"name": ("name", "customer", "vendor", "supplier", "display name", "company", "full name"),
           "phone": ("phone", "telephone", "mobile", "phone number"), "email": ("email", "e-mail", "email address"),
           "address": ("address", "billing address", "street"), "notes": ("notes", "note", "memo"),
           "kind": ("type", "kind"), "date": ("date", "transaction date", "posted", "posting date"),
           "amount": ("amount", "total", "value"), "money_in": ("money in", "deposit", "credit", "received", "in"),
           "money_out": ("money out", "payment", "debit", "spent", "withdrawal", "out"),
           "category": ("category", "account", "split", "type of expense"),
           "who": ("who", "name", "payee", "customer", "vendor", "supplier"),
           "note": ("note", "memo", "description", "details")}
MAX_ROWS = 100_000


@dataclass
class CsvData:
    header: list[str]
    rows: list[list[str]]


@dataclass
class ImportResult:
    added: int = 0
    skipped: int = 0
    problems: list[str] = field(default_factory=list)
    new_categories: list[str] = field(default_factory=list)
    new_contacts: list[str] = field(default_factory=list)


def read_csv(path: str) -> CsvData:
    with open(path, "rb") as fh:
        raw = fh.read()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    rows = [r for r in csv.reader(io.StringIO(text), dialect) if any(c.strip() for c in r)]
    if not rows:
        raise BooksError("That CSV file is empty.")
    if len(rows) > MAX_ROWS + 1:
        raise BooksError(f"That file has more than {MAX_ROWS:,} rows. Split it into smaller files.")
    header = [h.strip() for h in rows[0]]
    width = len(header)
    return CsvData(header, [(r + [""] * width)[:width] for r in rows[1:]])


def guess_mapping(header: list[str], fields: tuple[str, ...]) -> dict[str, int | None]:
    low = [h.strip().lower() for h in header]
    out: dict[str, int | None] = {}
    used: set[int] = set()
    for f in fields:
        out[f] = None
        for g in GUESSES.get(f, ()):
            if g in low and low.index(g) not in used:
                out[f] = low.index(g)
                used.add(out[f])
                break
    return out


def _cell(row, mapping, key) -> str:
    i = mapping.get(key)
    return row[i].strip() if i is not None and i < len(row) else ""


def _kind(text: str) -> str:
    t = text.lower()
    if "both" in t:
        return "both"
    if any(w in t for w in ("supplier", "vendor")):
        return "supplier"
    return "customer"


def import_contacts(books: Books, data: CsvData, mapping: dict, default_kind: str = "customer") -> ImportResult:
    if mapping.get("name") is None:
        raise BooksError("Pick which column holds the name.")
    res = ImportResult()
    seen = {c.name.lower() for c in books.contacts()}
    todo = []
    for n, row in enumerate(data.rows, start=2):
        name = _cell(row, mapping, "name")
        if not name:
            res.problems.append(f"Row {n}: no name.")
            continue
        if name.lower() in seen:
            res.skipped += 1          # already in the ledger: left as it is
            continue
        seen.add(name.lower())
        kind = _kind(_cell(row, mapping, "kind")) if mapping.get("kind") is not None else default_kind
        todo.append(Contact(name, kind, *(_cell(row, mapping, k) for k in ("phone", "email", "address", "notes"))))
    if res.problems:
        return res
    with books._write() as c:
        for ct in todo:
            c.execute("INSERT INTO contacts(name, kind, phone, email, address, notes) VALUES (?,?,?,?,?,?)",
                      (ct.name, ct.kind, ct.phone, ct.email, ct.address, ct.notes))
            res.new_contacts.append(ct.name)
    res.added = len(todo)
    return res


def import_money(books: Books, data: CsvData, mapping: dict, date_order: str = "YMD",
                 default_in: str = "Other money in", default_out: str = "Other costs") -> ImportResult:
    """Each row becomes one money-in or money-out entry. Use either an Amount column (+/-) or the two
    Money in / Money out columns."""
    if mapping.get("date") is None:
        raise BooksError("Pick which column holds the date.")
    if mapping.get("amount") is None and mapping.get("money_in") is None and mapping.get("money_out") is None:
        raise BooksError("Pick the Amount column, or the Money in / Money out columns.")
    res = ImportResult()
    plan = []
    for n, row in enumerate(data.rows, start=2):
        try:
            d = dates.parse_date(_cell(row, mapping, "date"), date_order)
            if mapping.get("amount") is not None:
                cents = money.parse_money(_cell(row, mapping, "amount"), allow_negative=True, allow_zero=True)
            else:
                i = _cell(row, mapping, "money_in")
                o = _cell(row, mapping, "money_out")
                cents = (money.parse_money(i, allow_zero=True) if i else 0) - (money.parse_money(o, allow_zero=True) if o else 0)
        except (dates.DateError, money.MoneyError) as exc:
            res.problems.append(f"Row {n}: {exc}")
            continue
        if cents == 0:
            res.skipped += 1
            continue
        kind = "in" if cents > 0 else "out"
        cat = _cell(row, mapping, "category") or (default_in if kind == "in" else default_out)
        plan.append((kind, d, abs(cents), cat, _cell(row, mapping, "who"), _cell(row, mapping, "note")))
    if res.problems:
        return res
    till = books.account_id("till")
    cat_ids: dict[tuple[str, str], int] = {}
    who_ids: dict[str, int] = {}
    with books._write() as c:
        for kind, d, cents, cat, who, note in plan:
            typ = "income" if kind == "in" else "expense"
            key = (cat.lower(), typ)
            if key not in cat_ids:
                r = c.execute("SELECT id FROM accounts WHERE name=? COLLATE NOCASE AND type=? AND system_key IS NULL",
                              (cat, typ)).fetchone()
                if r:
                    cat_ids[key] = r[0]
                    c.execute("UPDATE accounts SET archived=0 WHERE id=?", (r[0],))
                else:
                    cat_ids[key] = c.execute("INSERT INTO accounts(name, type) VALUES (?,?)", (cat, typ)).lastrowid
                    res.new_categories.append(cat)
            cid = None
            if who:
                if who.lower() not in who_ids:
                    r = c.execute("SELECT id FROM contacts WHERE name=? COLLATE NOCASE", (who,)).fetchone()
                    if r:
                        who_ids[who.lower()] = r[0]
                    else:
                        who_ids[who.lower()] = c.execute(
                            "INSERT INTO contacts(name, kind) VALUES (?,?)",
                            (who, "customer" if kind == "in" else "supplier")).lastrowid
                        res.new_contacts.append(who)
                cid = who_ids[who.lower()]
            sign = 1 if kind == "in" else -1
            books._post("money_" + kind, d, [(till, sign * cents, cid), (cat_ids[key], -sign * cents, cid)], cid, note)
            res.added += 1
    return res
