"""Plain reports over the ledger, CSV export of any report, and 'export everything'.

Money in / money out count what was *earned* and *spent* in the dates you pick (a sale on someone's tab counts
when it is charged, not when it is paid). The Net report also shows the till: cash that actually came in and went
out. Who-owes-what shows each tab as of the last day picked, plus what was charged and paid inside the dates.
"""
from __future__ import annotations

import csv
import datetime as dt
import os
from dataclasses import dataclass

from . import money
from .db import EXPENSE, INCOME, Books

CSV_DANGER = ("=", "+", "-", "@", "\t", "\r")


@dataclass
class Report:
    title: str
    start: str
    end: str
    columns: list[str]
    rows: list[list]                 # cells: str, or int cents for money columns
    money_cols: set[int]
    totals: dict[str, int]           # label -> cents (shown under the table)
    note: str = ""


def _by_type(books: Books, typ: str, start: str, end: str) -> list[tuple[str, int]]:
    sign = -1 if typ == INCOME else 1
    rows = books.con.execute(
        "SELECT a.name, SUM(p.amount) FROM postings p JOIN transactions t ON t.id=p.tx_id "
        "JOIN accounts a ON a.id=p.account_id WHERE a.type=? AND t.date BETWEEN ? AND ? "
        "GROUP BY a.id HAVING SUM(p.amount)<>0 ORDER BY a.name COLLATE NOCASE", (typ, start, end))
    return [(name, sign * total) for name, total in rows]


def money_in(books: Books, start: str, end: str) -> Report:
    rows = _by_type(books, INCOME, start, end)
    total = sum(r[1] for r in rows)
    return Report("Money in", start, end, ["Category", "Amount"], [[n, a] for n, a in rows], {1},
                  {"Total money in": total})


def money_out(books: Books, start: str, end: str) -> Report:
    rows = _by_type(books, EXPENSE, start, end)
    total = sum(r[1] for r in rows)
    return Report("Money out", start, end, ["Category", "Amount"], [[n, a] for n, a in rows], {1},
                  {"Total money out": total})


def till_movement(books: Books, start: str, end: str) -> tuple[int, int]:
    """(cash in, cash out) through the till in the dates, both >= 0."""
    r = books.con.execute(
        "SELECT COALESCE(SUM(CASE WHEN p.amount>0 THEN p.amount END),0), "
        "       COALESCE(SUM(CASE WHEN p.amount<0 THEN -p.amount END),0) "
        "FROM postings p JOIN transactions t ON t.id=p.tx_id WHERE p.account_id=? AND t.kind<>'opening' AND t.date BETWEEN ? AND ?",
        (books.account_id("till"), start, end)).fetchone()
    return r[0], r[1]


def net(books: Books, start: str, end: str) -> Report:
    inc = sum(a for _, a in _by_type(books, INCOME, start, end))
    exp = sum(a for _, a in _by_type(books, EXPENSE, start, end))
    cash_in, cash_out = till_movement(books, start, end)
    rows = [["Money in (earned)", inc], ["Money out (spent)", exp], ["Net (in minus out)", inc - exp],
            ["Cash into the till", cash_in], ["Cash out of the till", cash_out],
            ["Change in the till", cash_in - cash_out],
            [f"In the till & bank on {end}" if end < "9999" else "In the till & bank now",
             books.account_balance("till", end)]]
    return Report("Net", start, end, ["", "Amount"], rows, {1}, {"Net": inc - exp})


def who_owes(books: Books, start: str, end: str) -> Report:
    ar, ap = books.account_id("owed_to_you"), books.account_id("you_owe")
    period = {r[0]: r[1:] for r in books.con.execute(
        "SELECT p.contact_id, "
        " COALESCE(SUM(CASE WHEN p.account_id=? AND p.amount>0 THEN p.amount END),0), "
        " COALESCE(SUM(CASE WHEN p.account_id=? AND p.amount<0 THEN -p.amount END),0) "
        "FROM postings p JOIN transactions t ON t.id=p.tx_id WHERE t.date BETWEEN ? AND ? GROUP BY p.contact_id",
        (ar, ar, start, end))}
    rows = []
    for s in books.tabs(until=end):
        charged, paid = period.get(s.contact_id, (0, 0))
        rows.append([s.name, charged, paid, s.owed_to_you, s.you_owe])
    return Report("Who owes what", start, end, ["Name", "Added", "Paid", "Owes you", "You owe them"], rows,
                  {1, 2, 3, 4}, {"Owed to you": sum(r[3] for r in rows), "You owe": sum(r[4] for r in rows)},
                  f"Added and Paid count only these dates. Owes you and You owe them are what's still open on {end}.")


REPORTS = {"Money in": money_in, "Money out": money_out, "Net": net, "Who owes what": who_owes}


def run(books: Books, name: str, start: str, end: str) -> Report:
    if start > end:
        start, end = end, start
    return REPORTS[name](books, start, end)


# ---------------------------------------------------------------------------------------------------- CSV
def safe_cell(v) -> str:
    """Text for a CSV cell. Text that a spreadsheet would run as a formula gets a leading apostrophe."""
    s = "" if v is None else str(v)
    if s and s[0] in CSV_DANGER:
        try:
            float(s)
            return s          # a plain negative number stays a number
        except ValueError:
            return "'" + s
    return s


def write_csv(path: str, header: list[str], rows: list[list]) -> None:
    """UTF-8 with a byte-order mark so Excel shows accents and symbols correctly. Written atomically."""
    tmp = path + ".writing"
    with open(tmp, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow([safe_cell(h) for h in header])
        for r in rows:
            w.writerow([safe_cell(c) for c in r])
    os.replace(tmp, path)


def report_csv(report: Report, path: str) -> None:
    rows = [[money.plain(c) if i in report.money_cols and isinstance(c, int) else c for i, c in enumerate(r)]
            for r in report.rows]
    rows.append([])
    rows += [[label, money.plain(v)] for label, v in report.totals.items()]
    rows.append([f"Dates: {report.start} to {report.end}"])
    if report.note:
        rows.append([report.note])
    write_csv(path, report.columns, rows)


EXPORT_README = """TekTribe Ledger: everything, exported {when}
Ledger file: {books}

Plain CSV files (UTF-8). Amounts are decimal numbers with 2 places, no currency symbol.

contacts.csv       people and businesses
categories.csv     money-in and money-out categories (plus the built-in accounts)
money.csv          every movement through the till: money in, money out, payments
invoices.csv       invoices and tab charges with totals, paid and still owed
invoice_lines.csv  each line of each invoice
bills.csv          bills from suppliers with paid and still owed
tabs.csv           every tab balance (owes you / you owe)
ledger.csv         the full double-entry ledger: every posting, debit and credit, adding to zero per entry

These files are yours. TekTribe Ledger never locks or expires your data.
"""


def export_everything(books: Books, folder: str) -> list[str]:
    """Write every record to open CSV files in `folder` (created if needed). Returns the file paths."""
    os.makedirs(folder, exist_ok=True)
    c = books.con
    out = []

    def put(name, header, rows):
        p = os.path.join(folder, name)
        write_csv(p, header, rows)
        out.append(p)

    put("contacts.csv", ["id", "name", "kind", "phone", "email", "address", "notes"],
        [[x.id, x.name, x.kind, x.phone, x.email, x.address, x.notes] for x in books.contacts()])
    put("categories.csv", ["id", "name", "type", "built_in", "hidden"],
        [[r["id"], r["name"], r["type"], "yes" if r["system_key"] else "no", "yes" if r["archived"] else "no"]
         for r in c.execute("SELECT * FROM accounts ORDER BY type, name")])
    put("money.csv", ["entry_id", "date", "direction", "amount", "what", "who", "note", "invoice", "bill_id"],
        [[m.tx_id, m.date, "in" if m.amount > 0 else "out", money.plain(abs(m.amount)), m.what, m.contact_name,
          m.note, books.invoice(m.invoice_id).number if m.invoice_id else "", m.bill_id or ""]
         for m in reversed(books.money_rows())])
    invs = list(reversed(books.invoices()))
    put("invoices.csv", ["number", "date", "due_date", "customer", "subtotal", "tax_rate_percent", "tax", "total",
                         "paid", "still_owed", "status", "notes", "payment_note"],
        [[i.number, i.date, i.due_date, i.contact_name, money.plain(i.subtotal), str(i.tax_rate), money.plain(i.tax),
          money.plain(i.total), money.plain(i.paid), money.plain(i.balance), i.status, i.notes, i.payment_note]
         for i in invs])
    put("invoice_lines.csv", ["invoice", "line", "description", "quantity", "unit_price", "line_total", "category"],
        [[i.number, n + 1, l.description, money.fmt_qty(l.qty), money.plain(l.unit_cents), money.plain(l.total),
          books.category_name(l.account_id)] for i in invs for n, l in enumerate(i.lines)])
    put("bills.csv", ["bill_id", "date", "due_date", "supplier", "reference", "description", "category", "amount",
                      "paid", "still_owed", "status"],
        [[b.id, b.date, b.due_date, b.contact_name, b.reference, b.description, books.category_name(b.account_id),
          money.plain(b.amount), money.plain(b.paid), money.plain(b.balance), b.status]
         for b in reversed(books.bills())])
    put("tabs.csv", ["name", "kind", "owes_you", "you_owe", "last_activity"],
        [[s.name, s.kind, money.plain(s.owed_to_you), money.plain(s.you_owe), s.last_activity]
         for s in books.tabs(include_settled=True)])
    put("ledger.csv", ["entry_id", "date", "entry_kind", "account", "account_type", "debit", "credit", "who", "memo"],
        [[r["tx"], r["date"], r["kind"], r["acct"], r["type"], money.plain(r["amount"]) if r["amount"] > 0 else "",
          money.plain(-r["amount"]) if r["amount"] < 0 else "", r["who"] or "", r["memo"]]
         for r in c.execute(
             "SELECT t.id AS tx, t.date, t.kind, a.name AS acct, a.type, p.amount, ct.name AS who, t.memo "
             "FROM postings p JOIN transactions t ON t.id=p.tx_id JOIN accounts a ON a.id=p.account_id "
             "LEFT JOIN contacts ct ON ct.id=p.contact_id ORDER BY t.date, t.id, p.id")])
    readme = os.path.join(folder, "README.txt")
    with open(readme, "w", encoding="utf-8") as fh:
        fh.write(EXPORT_README.format(when=dt.datetime.now().strftime("%Y-%m-%d %H:%M"), books=books.path))
    out.append(readme)
    return out
