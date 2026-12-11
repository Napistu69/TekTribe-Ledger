"""The ledger file: one SQLite file the shop owns, with a double-entry ledger underneath.

Under the hood every event is a *transaction* made of *postings* (account, signed cents; debit > 0, credit < 0)
that always add up to zero. The screens never show debits or credits: they speak of money in, money out,
tabs and bills. Each friendly action below writes exactly one balanced shape:

    money in        Till +      / category (income) -
    money out       category +  / Till -
    invoice / tab   Owed to you + (contact) / each line's category - / sales tax -
    tab payment     Till +      / Owed to you - (contact)
    bill            category +  / You owe - (contact)
    bill payment    You owe +   / Till -
    starting cash   Till +      / Owner's money -   (what was in the till and bank on day one)

Safety rules:
  * Opening never writes. A file is first checked through a read-only connection (SQLite header, our
    application id, schema version, quick_check); anything else is refused untouched.
  * Every change runs in one BEGIN IMMEDIATE ... COMMIT; a failure rolls the whole change back.
  * Rollback journal (not WAL) and synchronous=FULL: the ledger stays one self-contained file.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import os
import pathlib
import re
import sqlite3
from dataclasses import dataclass, field
from decimal import Decimal

from . import LEDGER_EXT, is_ledger_path, money

APPLICATION_ID = 0x54544C47        # "TTLG": the marker in every TekLedger file (kept from TekTribe Ledger 0.2); nothing else is opened
SCHEMA_VERSION = 1
SQLITE_HEADER = b"SQLite format 3\x00"

ASSET, LIABILITY, EQUITY, INCOME, EXPENSE = "asset", "liability", "equity", "income", "expense"
KIND_TO_TYPE = {"in": INCOME, "out": EXPENSE}

SYSTEM_ACCOUNTS = (  # key, type, friendly name
    ("till", ASSET, "Till & bank"),
    ("owed_to_you", ASSET, "Owed to you (tabs & invoices)"),
    ("you_owe", LIABILITY, "You owe (bills)"),
    ("sales_tax", LIABILITY, "Sales tax collected"),
    ("owner", EQUITY, "Owner's money"),
)
DEFAULT_CATEGORIES = {
    INCOME: ("Sales", "Services", "Donations & gifts", "Other money in"),
    EXPENSE: ("Stock & supplies", "Rent", "Power & water", "Card & bank fees", "Wages",
              "Repairs & upkeep", "Other costs"),
}
CONTACT_KINDS = ("customer", "supplier", "both")

SCHEMA = """
CREATE TABLE accounts (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  type TEXT NOT NULL CHECK (type IN ('asset','liability','equity','income','expense')),
  system_key TEXT UNIQUE,
  archived INTEGER NOT NULL DEFAULT 0,
  UNIQUE (name, type)
);
CREATE TABLE contacts (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  kind TEXT NOT NULL DEFAULT 'customer' CHECK (kind IN ('customer','supplier','both')),
  phone TEXT NOT NULL DEFAULT '',
  email TEXT NOT NULL DEFAULT '',
  address TEXT NOT NULL DEFAULT '',
  notes TEXT NOT NULL DEFAULT ''
);
CREATE TABLE invoices (
  id INTEGER PRIMARY KEY,
  number TEXT NOT NULL UNIQUE,
  contact_id INTEGER NOT NULL REFERENCES contacts(id),
  date TEXT NOT NULL,
  due_date TEXT NOT NULL DEFAULT '',
  tax_rate TEXT NOT NULL DEFAULT '0',
  notes TEXT NOT NULL DEFAULT '',
  payment_note TEXT NOT NULL DEFAULT ''
);
CREATE TABLE invoice_lines (
  id INTEGER PRIMARY KEY,
  invoice_id INTEGER NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
  position INTEGER NOT NULL,
  description TEXT NOT NULL,
  qty TEXT NOT NULL,
  unit_cents INTEGER NOT NULL CHECK (unit_cents >= 0),
  account_id INTEGER NOT NULL REFERENCES accounts(id)
);
CREATE TABLE bills (
  id INTEGER PRIMARY KEY,
  contact_id INTEGER NOT NULL REFERENCES contacts(id),
  date TEXT NOT NULL,
  due_date TEXT NOT NULL DEFAULT '',
  reference TEXT NOT NULL DEFAULT '',
  description TEXT NOT NULL DEFAULT '',
  amount INTEGER NOT NULL CHECK (amount > 0),
  account_id INTEGER NOT NULL REFERENCES accounts(id)
);
CREATE TABLE transactions (
  id INTEGER PRIMARY KEY,
  date TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('money_in','money_out','invoice','bill','payment_in','payment_out','opening')),
  contact_id INTEGER REFERENCES contacts(id),
  memo TEXT NOT NULL DEFAULT '',
  invoice_id INTEGER REFERENCES invoices(id) ON DELETE CASCADE,
  bill_id INTEGER REFERENCES bills(id) ON DELETE CASCADE
);
CREATE TABLE postings (
  id INTEGER PRIMARY KEY,
  tx_id INTEGER NOT NULL REFERENCES transactions(id) ON DELETE CASCADE,
  account_id INTEGER NOT NULL REFERENCES accounts(id),
  amount INTEGER NOT NULL CHECK (amount <> 0),
  contact_id INTEGER REFERENCES contacts(id)
);
CREATE INDEX postings_tx ON postings(tx_id);
CREATE INDEX postings_account ON postings(account_id);
CREATE INDEX tx_date ON transactions(date);
CREATE INDEX tx_invoice ON transactions(invoice_id);
CREATE INDEX tx_bill ON transactions(bill_id);
"""


class BooksError(Exception):
    """Something the shopkeeper can fix; the message is plain words."""


@dataclass
class Contact:
    name: str
    kind: str = "customer"
    phone: str = ""
    email: str = ""
    address: str = ""
    notes: str = ""
    id: int | None = None


@dataclass
class Line:
    description: str
    qty: Decimal
    unit_cents: int
    account_id: int

    @property
    def total(self) -> int:
        return money.line_total(self.qty, self.unit_cents)


@dataclass
class Invoice:
    contact_id: int
    date: str
    lines: list[Line]
    number: str = ""
    due_date: str = ""
    tax_rate: Decimal = Decimal(0)
    notes: str = ""
    payment_note: str = ""
    id: int | None = None
    contact_name: str = ""
    paid: int = 0

    @property
    def subtotal(self) -> int:
        return sum(l.total for l in self.lines)

    @property
    def tax(self) -> int:
        return money.tax_on(self.subtotal, self.tax_rate)

    @property
    def total(self) -> int:
        return self.subtotal + self.tax

    @property
    def balance(self) -> int:
        return self.total - self.paid

    @property
    def status(self) -> str:
        return _status(self.total, self.paid, self.due_date)


@dataclass
class Bill:
    contact_id: int
    date: str
    amount: int
    account_id: int
    reference: str = ""
    description: str = ""
    due_date: str = ""
    id: int | None = None
    contact_name: str = ""
    paid: int = 0

    @property
    def balance(self) -> int:
        return self.amount - self.paid

    @property
    def status(self) -> str:
        return _status(self.amount, self.paid, self.due_date)


STATUS_LABELS = {"paid": "Paid", "part": "Part paid", "unpaid": "Not paid", "overdue": "Overdue"}


def _status(total: int, paid: int, due: str) -> str:
    if paid >= total:
        return "paid"
    if due and due < dt.date.today().isoformat():
        return "overdue"
    return "part" if paid else "unpaid"


@dataclass
class MoneyRow:
    """One movement of money through the till (what the 'Money in & out' page lists)."""
    tx_id: int
    date: str
    kind: str
    amount: int            # + in, - out
    what: str
    contact_id: int | None
    contact_name: str
    note: str
    category_id: int | None = None
    invoice_id: int | None = None
    bill_id: int | None = None

    @property
    def editable(self) -> bool:
        return self.kind in ("money_in", "money_out")


@dataclass
class TabRow:
    date: str
    what: str
    charge: int
    payment: int
    balance: int
    invoice_id: int | None = None
    bill_id: int | None = None
    tx_id: int | None = None


@dataclass
class TabSummary:
    contact_id: int
    name: str
    kind: str
    owed_to_you: int
    you_owe: int
    last_activity: str = ""


def _text(v) -> str:
    return str(v or "").strip()


def _check_file(path: str) -> None:
    """Validate an existing ledger file without writing a single byte."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(16)
    except OSError as exc:
        raise BooksError(f"Couldn't open the file: {exc.strerror or exc}.") from None
    if head != SQLITE_HEADER:
        raise BooksError("This isn't a TekLedger file. Nothing was changed.")
    uri = _ro_uri(path)
    try:
        con = sqlite3.connect(uri, uri=True)
    except sqlite3.Error as exc:
        raise BooksError(f"Couldn't read the file ({exc}). Nothing was changed.") from None
    try:
        app_id = con.execute("PRAGMA application_id").fetchone()[0]
        version = con.execute("PRAGMA user_version").fetchone()[0]
        if app_id != APPLICATION_ID:
            raise BooksError("This is a database, but not a TekLedger file. Nothing was changed.")
        if version > SCHEMA_VERSION:
            raise BooksError("This ledger was made by a newer TekLedger. Please update the app to open them.")
        ok = con.execute("PRAGMA quick_check").fetchone()[0]
        if ok != "ok":
            raise BooksError("This ledger file looks damaged. Open a backup copy instead. Nothing was changed.")
    except sqlite3.DatabaseError as exc:
        raise BooksError(f"Couldn't read the file ({exc}). Nothing was changed.") from None
    finally:
        con.close()


def _ro_uri(path: str) -> str:
    """file: URI for a read-only connection (handles spaces, accents and Windows drive letters)."""
    return pathlib.Path(os.path.abspath(path)).as_uri() + "?mode=ro"


class Books:
    """An open ledger file. Use Books.create(path) or Books.open(path); close() when done."""

    def __init__(self, path: str, con: sqlite3.Connection):
        self.path = path
        self.con = con
        # Told "begin", then "commit" or "rollback", around every change (the app's Saved indicator listens).
        self.on_write = None
        self._sys = {r["system_key"]: r["id"] for r in con.execute(
            "SELECT id, system_key FROM accounts WHERE system_key IS NOT NULL")}

    # ------------------------------------------------------------------ open / create / close
    @staticmethod
    def _connect(path: str) -> sqlite3.Connection:
        con = sqlite3.connect(path, isolation_level=None, timeout=10)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
        con.execute("PRAGMA synchronous = FULL")
        return con

    @classmethod
    def open(cls, path: str) -> "Books":
        if not is_ledger_path(path):
            raise BooksError(f"TekLedger only opens {LEDGER_EXT} files. Nothing was changed.")
        if not os.path.isfile(path):
            raise BooksError("That ledger file doesn't exist (moved or renamed?).")
        _check_file(path)
        return cls(path, cls._connect(path))

    @classmethod
    def create(cls, path: str) -> "Books":
        """Make a new, empty ledger file. Refuses to replace an existing file."""
        if not is_ledger_path(path):
            raise BooksError(f"A ledger file name has to end in {LEDGER_EXT}.")
        if os.path.exists(path):
            raise BooksError("A file with that name already exists. Pick another name, or open it instead.")
        tmp = path + ".creating"
        with contextlib.suppress(FileNotFoundError):
            os.remove(tmp)
        con = sqlite3.connect(tmp, isolation_level=None)
        try:
            con.execute(f"PRAGMA application_id = {APPLICATION_ID}")
            con.execute("BEGIN")
            for stmt in [s for s in SCHEMA.split(";") if s.strip()]:
                con.execute(stmt)
            for key, typ, name in SYSTEM_ACCOUNTS:
                con.execute("INSERT INTO accounts(name, type, system_key) VALUES (?,?,?)", (name, typ, key))
            for typ, names in DEFAULT_CATEGORIES.items():
                for name in names:
                    con.execute("INSERT INTO accounts(name, type) VALUES (?,?)", (name, typ))
            con.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            con.execute("COMMIT")
        except Exception:
            con.close()
            with contextlib.suppress(OSError):
                os.remove(tmp)
            raise
        con.close()
        os.replace(tmp, path)
        return cls.open(path)

    def close(self) -> None:
        with contextlib.suppress(Exception):
            self.con.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _tell(self, event: str) -> None:
        if self.on_write:
            with contextlib.suppress(Exception):      # a display hiccup must never break a write
                self.on_write(event)

    @property
    def application_id(self) -> int:
        return self.con.execute("PRAGMA application_id").fetchone()[0]

    @contextlib.contextmanager
    def _write(self):
        self._tell("begin")
        self.con.execute("BEGIN IMMEDIATE")
        try:
            yield self.con
        except BaseException:
            self.con.execute("ROLLBACK")
            self._tell("rollback")
            raise
        else:
            self.con.execute("COMMIT")
            self._tell("commit")

    def backup_to(self, dest: str) -> None:
        """A consistent copy of the whole ledger file (safe while open). It's written beside the destination,
        checked like any file being opened, and only then given its name. The open file itself is only read."""
        if os.path.abspath(dest) == os.path.abspath(self.path):
            raise BooksError("Pick a different file name for the copy.")
        tmp = dest + ".copying"
        with contextlib.suppress(FileNotFoundError):
            os.remove(tmp)
        out = sqlite3.connect(tmp)
        try:
            self.con.backup(out)
            out.close()
            _check_file(tmp)                           # the copy must open before it takes the name
        except Exception:
            out.close()
            with contextlib.suppress(OSError):
                os.remove(tmp)
            raise
        os.replace(tmp, dest)

    # ------------------------------------------------------------------ ledger core
    def account_id(self, key: str) -> int:
        return self._sys[key]

    def _post(self, kind: str, date: str, lines: list[tuple[int, int, int | None]], contact_id=None, memo="",
              invoice_id=None, bill_id=None, tx_id=None) -> int:
        """Write one balanced transaction. lines: (account_id, signed cents, contact_id). Call inside _write()."""
        lines = [l for l in lines if l[1] != 0]
        if not lines or sum(l[1] for l in lines) != 0:
            raise AssertionError(f"unbalanced transaction: {lines}")
        c = self.con
        if tx_id is None:
            tx_id = c.execute("INSERT INTO transactions(date, kind, contact_id, memo, invoice_id, bill_id) "
                              "VALUES (?,?,?,?,?,?)", (date, kind, contact_id, memo, invoice_id, bill_id)).lastrowid
        else:
            c.execute("UPDATE transactions SET date=?, kind=?, contact_id=?, memo=? WHERE id=?",
                      (date, kind, contact_id, memo, tx_id))
            c.execute("DELETE FROM postings WHERE tx_id=?", (tx_id,))
        c.executemany("INSERT INTO postings(tx_id, account_id, amount, contact_id) VALUES (?,?,?,?)",
                      [(tx_id, a, amt, who) for a, amt, who in lines])
        return tx_id

    def unbalanced(self) -> list[int]:
        """Transactions whose postings don't add up to zero (always empty unless the file was tampered with)."""
        return [r[0] for r in self.con.execute(
            "SELECT t.id FROM transactions t LEFT JOIN postings p ON p.tx_id=t.id GROUP BY t.id "
            "HAVING COALESCE(SUM(p.amount),0) <> 0 OR COUNT(p.id) = 0")]

    def account_balance(self, key_or_id, until: str = "9999-12-31", contact_id=None) -> int:
        aid = self._sys[key_or_id] if isinstance(key_or_id, str) else key_or_id
        q = ("SELECT COALESCE(SUM(p.amount),0) FROM postings p JOIN transactions t ON t.id=p.tx_id "
             "WHERE p.account_id=? AND t.date<=?")
        args = [aid, until]
        if contact_id is not None:
            q += " AND p.contact_id=?"
            args.append(contact_id)
        return self.con.execute(q, args).fetchone()[0]

    # ------------------------------------------------------------------ categories
    def categories(self, kind: str, include_archived: bool = False) -> list[sqlite3.Row]:
        q = "SELECT id, name, type FROM accounts WHERE type=? AND system_key IS NULL"
        if not include_archived:
            q += " AND archived=0"
        return list(self.con.execute(q + " ORDER BY name COLLATE NOCASE", (KIND_TO_TYPE[kind],)))

    def category_name(self, account_id: int) -> str:
        r = self.con.execute("SELECT name FROM accounts WHERE id=?", (account_id,)).fetchone()
        return r[0] if r else ""

    def _category_kind(self, account_id) -> str | None:
        r = self.con.execute("SELECT type FROM accounts WHERE id=? AND system_key IS NULL", (account_id,)).fetchone()
        return {INCOME: "in", EXPENSE: "out"}.get(r[0]) if r else None

    def add_category(self, name: str, kind: str) -> int:
        name = _text(name)
        if not name:
            raise BooksError("Please type a name for the category.")
        typ = KIND_TO_TYPE[kind]
        with self._write() as c:
            r = c.execute("SELECT id, archived FROM accounts WHERE name=? AND type=?", (name, typ)).fetchone()
            if r and not r["archived"]:
                raise BooksError(f"There's already a category called \u201c{name}\u201d.")
            if r:
                c.execute("UPDATE accounts SET archived=0 WHERE id=?", (r["id"],))
                return r["id"]
            return c.execute("INSERT INTO accounts(name, type) VALUES (?,?)", (name, typ)).lastrowid

    def find_or_add_category(self, name: str, kind: str) -> int:
        r = self.con.execute("SELECT id FROM accounts WHERE name=? COLLATE NOCASE AND type=? AND system_key IS NULL",
                             (_text(name), KIND_TO_TYPE[kind])).fetchone()
        return r[0] if r else self.add_category(name, kind)

    def rename_category(self, account_id: int, name: str) -> None:
        name = _text(name)
        if not name:
            raise BooksError("Please type a name for the category.")
        if self._category_kind(account_id) is None:
            raise BooksError("That category can't be renamed.")
        try:
            with self._write() as c:
                c.execute("UPDATE accounts SET name=? WHERE id=?", (name, account_id))
        except sqlite3.IntegrityError:
            raise BooksError(f"There's already a category called \u201c{name}\u201d.") from None

    def remove_category(self, account_id: int) -> str:
        """Delete an unused category; a used one is hidden from pick lists instead (its history stays)."""
        if self._category_kind(account_id) is None:
            raise BooksError("That category can't be removed.")
        used = self.con.execute(
            "SELECT (SELECT COUNT(*) FROM postings WHERE account_id=?) + "
            "(SELECT COUNT(*) FROM invoice_lines WHERE account_id=?) + "
            "(SELECT COUNT(*) FROM bills WHERE account_id=?)", (account_id,) * 3).fetchone()[0]
        with self._write() as c:
            if used:
                c.execute("UPDATE accounts SET archived=1 WHERE id=?", (account_id,))
                return "hidden"
            c.execute("DELETE FROM accounts WHERE id=?", (account_id,))
            return "deleted"

    # ------------------------------------------------------------------ contacts
    def contacts(self, kind: str | None = None) -> list[Contact]:
        q = "SELECT * FROM contacts"
        args: list = []
        if kind == "customer":
            q += " WHERE kind IN ('customer','both')"
        elif kind == "supplier":
            q += " WHERE kind IN ('supplier','both')"
        rows = self.con.execute(q + " ORDER BY name COLLATE NOCASE", args)
        return [Contact(r["name"], r["kind"], r["phone"], r["email"], r["address"], r["notes"], r["id"]) for r in rows]

    def contact(self, contact_id: int) -> Contact:
        r = self.con.execute("SELECT * FROM contacts WHERE id=?", (contact_id,)).fetchone()
        if not r:
            raise BooksError("That person or business isn't in this ledger any more.")
        return Contact(r["name"], r["kind"], r["phone"], r["email"], r["address"], r["notes"], r["id"])

    def find_contact(self, name: str) -> int | None:
        r = self.con.execute("SELECT id FROM contacts WHERE name=? COLLATE NOCASE", (_text(name),)).fetchone()
        return r[0] if r else None

    def save_contact(self, ct: Contact) -> int:
        name = _text(ct.name)
        if not name:
            raise BooksError("Please type a name.")
        if ct.kind not in CONTACT_KINDS:
            raise BooksError("Pick customer, supplier or both.")
        vals = (name, ct.kind, _text(ct.phone), _text(ct.email), str(ct.address or "").strip(), str(ct.notes or "").strip())
        with self._write() as c:
            if ct.id is None:
                ct.id = c.execute("INSERT INTO contacts(name, kind, phone, email, address, notes) VALUES (?,?,?,?,?,?)",
                                  vals).lastrowid
            else:
                c.execute("UPDATE contacts SET name=?, kind=?, phone=?, email=?, address=?, notes=? WHERE id=?",
                          vals + (ct.id,))
        return ct.id

    def delete_contact(self, contact_id: int) -> None:
        used = self.con.execute(
            "SELECT (SELECT COUNT(*) FROM transactions WHERE contact_id=?) + "
            "(SELECT COUNT(*) FROM invoices WHERE contact_id=?) + (SELECT COUNT(*) FROM bills WHERE contact_id=?)",
            (contact_id,) * 3).fetchone()[0]
        if used:
            raise BooksError("This person has money, invoices or bills recorded, so they stay in the ledger. "
                             "You can rename them, or remove those records first.")
        with self._write() as c:
            c.execute("DELETE FROM contacts WHERE id=?", (contact_id,))

    # ------------------------------------------------------------------ starting cash
    def starting_cash(self) -> tuple[str, int]:
        r = self.con.execute("SELECT t.date, p.amount FROM transactions t JOIN postings p ON p.tx_id=t.id "
                             "WHERE t.kind='opening' AND p.account_id=?", (self._sys["till"],)).fetchone()
        return (r[0], r[1]) if r else ("", 0)

    def set_starting_cash(self, date: str, amount: int) -> None:
        """What was in the till and bank when you started this ledger. 0 removes it. Setting it again replaces it."""
        amount = money.parse_money(amount, allow_negative=True, allow_zero=True)
        with self._write() as c:
            c.execute("DELETE FROM transactions WHERE kind='opening'")
            if amount:
                self._post("opening", date, [(self._sys["till"], amount, None), (self._sys["owner"], -amount, None)],
                           memo="Starting cash")

    # ------------------------------------------------------------------ money in / money out
    def record_money(self, kind: str, date: str, amount: int, category_id: int, contact_id=None, note="",
                     tx_id=None) -> int:
        """kind 'in' or 'out'. amount in whole cents, above zero. Pass tx_id to change an existing one."""
        if kind not in ("in", "out"):
            raise ValueError(kind)
        amount = money.parse_money(amount)
        if self._category_kind(category_id) != kind:
            raise BooksError("Pick a category for this entry.")
        if tx_id is not None:
            r = self.con.execute("SELECT kind FROM transactions WHERE id=?", (tx_id,)).fetchone()
            if not r or r[0] not in ("money_in", "money_out"):
                raise BooksError("Only plain money in / money out entries can be changed here.")
        till = self._sys["till"]
        sign = 1 if kind == "in" else -1
        lines = [(till, sign * amount, contact_id), (category_id, -sign * amount, contact_id)]
        with self._write():
            return self._post("money_" + kind, date, lines, contact_id, _text(note), tx_id=tx_id)

    def delete_transaction(self, tx_id: int) -> None:
        """Remove a money entry or a single payment (never an invoice/bill itself: delete those instead)."""
        r = self.con.execute("SELECT kind FROM transactions WHERE id=?", (tx_id,)).fetchone()
        if not r:
            return
        if r[0] in ("invoice", "bill", "opening"):
            raise BooksError("Change this one from its own screen (the invoice, the bill, or Starting cash).")
        with self._write() as c:
            c.execute("DELETE FROM transactions WHERE id=?", (tx_id,))

    def money_rows(self, start: str = "0001-01-01", end: str = "9999-12-31", kind: str | None = None) -> list[MoneyRow]:
        till = self._sys["till"]
        q = ("SELECT t.id, t.date, t.kind, t.memo, t.contact_id, t.invoice_id, t.bill_id, c.name AS cname, "
             " (SELECT SUM(amount) FROM postings WHERE tx_id=t.id AND account_id=?) AS amt, "
             " (SELECT p.account_id FROM postings p JOIN accounts a ON a.id=p.account_id "
             "   WHERE p.tx_id=t.id AND a.type IN ('income','expense') LIMIT 1) AS cat, "
             " i.number AS inv, b.reference AS bref "
             "FROM transactions t LEFT JOIN contacts c ON c.id=t.contact_id "
             "LEFT JOIN invoices i ON i.id=t.invoice_id LEFT JOIN bills b ON b.id=t.bill_id "
             "WHERE t.kind IN ('money_in','money_out','payment_in','payment_out','opening') AND t.date BETWEEN ? AND ? ")
        args: list = [till, start, end]
        if kind == "in":
            q += "AND t.kind IN ('money_in','payment_in') "
        elif kind == "out":
            q += "AND t.kind IN ('money_out','payment_out') "
        q += "ORDER BY t.date DESC, t.id DESC"
        out = []
        for r in self.con.execute(q, args):
            if r["kind"] == "payment_in":
                what = f"Payment for {r['inv']}" if r["inv"] else "Tab payment"
            elif r["kind"] == "payment_out":
                what = "Bill paid" + (f": {r['bref']}" if r["bref"] else "")
            elif r["kind"] == "opening":
                what = "Starting cash"
            else:
                what = self.category_name(r["cat"]) if r["cat"] else ""
            out.append(MoneyRow(r["id"], r["date"], r["kind"], r["amt"] or 0, what, r["contact_id"],
                                r["cname"] or "", r["memo"], r["cat"], r["invoice_id"], r["bill_id"]))
        return out

    # ------------------------------------------------------------------ invoices (and tab charges)
    def next_invoice_number(self) -> str:
        best = 0
        for (num,) in self.con.execute("SELECT number FROM invoices"):
            m = re.search(r"(\d+)\s*$", num)
            if m:
                best = max(best, int(m.group(1)))
        n = best + 1
        while True:
            cand = f"INV-{n:04d}"
            if not self.con.execute("SELECT 1 FROM invoices WHERE number=?", (cand,)).fetchone():
                return cand
            n += 1

    def _paid_on_invoice(self, invoice_id: int) -> int:
        return self.con.execute(
            "SELECT COALESCE(SUM(p.amount),0) FROM postings p JOIN transactions t ON t.id=p.tx_id "
            "WHERE t.invoice_id=? AND t.kind='payment_in' AND p.account_id=?",
            (invoice_id, self._sys["till"])).fetchone()[0]

    def save_invoice(self, inv: Invoice) -> int:
        if not inv.lines:
            raise BooksError("Add at least one line to the invoice.")
        for l in inv.lines:
            if not _text(l.description):
                raise BooksError("Every line needs a description.")
            if self._category_kind(l.account_id) != "in":
                raise BooksError("Every line needs a money-in category.")
        if inv.total <= 0:
            raise BooksError("The invoice total must be above zero.")
        self.contact(inv.contact_id)
        number = _text(inv.number) or self.next_invoice_number()
        clash = self.con.execute("SELECT id FROM invoices WHERE number=?", (number,)).fetchone()
        if clash and clash[0] != inv.id:
            raise BooksError(f"Invoice number {number} is already used.")
        if inv.due_date and inv.due_date < inv.date:
            raise BooksError("The due date can't be before the invoice date.")
        if inv.id is not None:
            old = self.invoice(inv.id)
            if old.paid and inv.total < old.paid:
                raise BooksError(f"Payments of {money.plain(old.paid)} are already recorded, so the total can't go "
                                 "below that. Mark it unpaid first if you need to.")
            if old.paid and inv.contact_id != old.contact_id:
                raise BooksError("This invoice has payments recorded, so its customer can't change. "
                                 "Mark it unpaid first if you need to.")
        vals = (number, inv.contact_id, inv.date, inv.due_date or "", str(inv.tax_rate), _text(inv.notes),
                _text(inv.payment_note))
        # credit each category with its lines' share; tax to its own account
        per_cat: dict[int, int] = {}
        for l in inv.lines:
            per_cat[l.account_id] = per_cat.get(l.account_id, 0) + l.total
        lines = [(self._sys["owed_to_you"], inv.total, inv.contact_id)]
        lines += [(aid, -amt, inv.contact_id) for aid, amt in per_cat.items()]
        lines.append((self._sys["sales_tax"], -inv.tax, inv.contact_id))
        memo = f"Invoice {number}"
        with self._write() as c:
            if inv.id is None:
                inv.id = c.execute("INSERT INTO invoices(number, contact_id, date, due_date, tax_rate, notes, payment_note) "
                                   "VALUES (?,?,?,?,?,?,?)", vals).lastrowid
                tx = None
            else:
                c.execute("UPDATE invoices SET number=?, contact_id=?, date=?, due_date=?, tax_rate=?, notes=?, "
                          "payment_note=? WHERE id=?", vals + (inv.id,))
                c.execute("DELETE FROM invoice_lines WHERE invoice_id=?", (inv.id,))
                r = c.execute("SELECT id FROM transactions WHERE invoice_id=? AND kind='invoice'", (inv.id,)).fetchone()
                tx = r[0] if r else None
            c.executemany("INSERT INTO invoice_lines(invoice_id, position, description, qty, unit_cents, account_id) "
                          "VALUES (?,?,?,?,?,?)",
                          [(inv.id, i, _text(l.description), str(l.qty), l.unit_cents, l.account_id)
                           for i, l in enumerate(inv.lines)])
            self._post("invoice", inv.date, lines, inv.contact_id, memo, invoice_id=inv.id, tx_id=tx)
        inv.number = number
        return inv.id

    def invoice(self, invoice_id: int) -> Invoice:
        r = self.con.execute("SELECT i.*, c.name AS cname FROM invoices i JOIN contacts c ON c.id=i.contact_id "
                             "WHERE i.id=?", (invoice_id,)).fetchone()
        if not r:
            raise BooksError("That invoice isn't in this ledger any more.")
        lines = [Line(l["description"], Decimal(l["qty"]), l["unit_cents"], l["account_id"]) for l in self.con.execute(
            "SELECT * FROM invoice_lines WHERE invoice_id=? ORDER BY position", (invoice_id,))]
        return Invoice(r["contact_id"], r["date"], lines, r["number"], r["due_date"], Decimal(r["tax_rate"]),
                       r["notes"], r["payment_note"], r["id"], r["cname"], self._paid_on_invoice(invoice_id))

    def invoices(self, contact_id: int | None = None, open_only: bool = False) -> list[Invoice]:
        q, args = "SELECT id FROM invoices", []
        if contact_id is not None:
            q, args = q + " WHERE contact_id=?", [contact_id]
        out = [self.invoice(r[0]) for r in self.con.execute(q + " ORDER BY date DESC, id DESC", args)]
        return [i for i in out if i.balance > 0] if open_only else out

    def delete_invoice(self, invoice_id: int) -> None:
        """Deletes the invoice, its lines and any payments recorded against it."""
        with self._write() as c:
            c.execute("DELETE FROM invoices WHERE id=?", (invoice_id,))

    def record_invoice_payment(self, invoice_id: int, date: str, amount: int, note: str = "") -> int:
        inv = self.invoice(invoice_id)
        amount = money.parse_money(amount)
        if amount > inv.balance:
            raise BooksError(f"That's more than is still owed on {inv.number} ({money.plain(inv.balance)}).")
        lines = [(self._sys["till"], amount, inv.contact_id), (self._sys["owed_to_you"], -amount, inv.contact_id)]
        with self._write():
            return self._post("payment_in", date, lines, inv.contact_id, _text(note), invoice_id=invoice_id)

    def mark_invoice_paid(self, invoice_id: int, date: str) -> int | None:
        inv = self.invoice(invoice_id)
        return self.record_invoice_payment(invoice_id, date, inv.balance) if inv.balance > 0 else None

    def mark_invoice_unpaid(self, invoice_id: int) -> None:
        with self._write() as c:
            c.execute("DELETE FROM transactions WHERE invoice_id=? AND kind='payment_in'", (invoice_id,))

    # ------------------------------------------------------------------ community tab
    def add_to_tab(self, contact_id: int, date: str, description: str, amount: int, category_id: int) -> int:
        """A quick charge on someone's tab: a one-line invoice, numbered like any other."""
        inv = Invoice(contact_id, date, [Line(description, Decimal(1), money.parse_money(amount), category_id)],
                      payment_note="")
        return self.save_invoice(inv)

    def pay_tab(self, contact_id: int, date: str, amount: int, note: str = "") -> list[int]:
        """A payment towards someone's tab, applied to their oldest unpaid charges first."""
        amount = money.parse_money(amount)
        open_invs = sorted(self.invoices(contact_id, open_only=True), key=lambda i: (i.date, i.id))
        owed = sum(i.balance for i in open_invs)
        if amount > owed:
            raise BooksError(f"That's more than the tab ({money.plain(owed)}).")
        till, ar = self._sys["till"], self._sys["owed_to_you"]
        made = []
        with self._write():
            left = amount
            for inv in open_invs:
                if left <= 0:
                    break
                part = min(left, inv.balance)
                made.append(self._post("payment_in", date, [(till, part, contact_id), (ar, -part, contact_id)],
                                       contact_id, _text(note), invoice_id=inv.id))
                left -= part
        return made

    def tab(self, contact_id: int, side: str = "owed_to_you") -> list[TabRow]:
        """Someone's running tab, oldest first. side 'owed_to_you' (customers) or 'you_owe' (suppliers)."""
        acct = self._sys[side]
        sign = 1 if side == "owed_to_you" else -1
        rows = self.con.execute(
            "SELECT t.id, t.date, t.kind, t.memo, t.invoice_id, t.bill_id, SUM(p.amount) AS amt, "
            " i.number AS inv, b.reference AS bref, b.description AS bdesc "
            "FROM postings p JOIN transactions t ON t.id=p.tx_id "
            "LEFT JOIN invoices i ON i.id=t.invoice_id LEFT JOIN bills b ON b.id=t.bill_id "
            "WHERE p.account_id=? AND p.contact_id=? GROUP BY t.id ORDER BY t.date, t.id", (acct, contact_id))
        out, bal = [], 0
        for r in rows:
            amt = sign * r["amt"]
            bal += amt
            if r["kind"] == "invoice":
                first = self.con.execute("SELECT description FROM invoice_lines WHERE invoice_id=? ORDER BY position",
                                         (r["invoice_id"],)).fetchall()
                what = f"{r['inv']}: {first[0][0]}" if first else r["inv"]
                if len(first) > 1:
                    what += f" (+{len(first) - 1} more)"
            elif r["kind"] == "bill":
                what = "Bill" + (f" {r['bref']}" if r["bref"] else "") + (f": {r['bdesc']}" if r["bdesc"] else "")
            else:
                what = "Paid" + (f" ({r['inv']})" if r["inv"] else "") + (f": {r['memo']}" if r["memo"] else "")
            out.append(TabRow(r["date"], what, max(amt, 0), max(-amt, 0), bal, r["invoice_id"], r["bill_id"], r["id"]))
        return out

    def tabs(self, until: str = "9999-12-31", include_settled: bool = False) -> list[TabSummary]:
        ar, ap = self._sys["owed_to_you"], self._sys["you_owe"]
        rows = self.con.execute(
            "SELECT c.id, c.name, c.kind, "
            " COALESCE(SUM(CASE WHEN p.account_id=? THEN p.amount END),0) AS ar, "
            " COALESCE(SUM(CASE WHEN p.account_id=? THEN -p.amount END),0) AS ap, MAX(t.date) AS last "
            "FROM contacts c LEFT JOIN postings p ON p.contact_id=c.id AND p.account_id IN (?,?) "
            "LEFT JOIN transactions t ON t.id=p.tx_id AND t.date<=? "
            "WHERE p.id IS NULL OR t.id IS NOT NULL "
            "GROUP BY c.id ORDER BY c.name COLLATE NOCASE", (ar, ap, ar, ap, until))
        out = [TabSummary(r["id"], r["name"], r["kind"], r["ar"], r["ap"], r["last"] or "") for r in rows]
        return out if include_settled else [s for s in out if s.owed_to_you or s.you_owe]

    # ------------------------------------------------------------------ bills (what you owe suppliers)
    def _paid_on_bill(self, bill_id: int) -> int:
        return -self.con.execute(
            "SELECT COALESCE(SUM(p.amount),0) FROM postings p JOIN transactions t ON t.id=p.tx_id "
            "WHERE t.bill_id=? AND t.kind='payment_out' AND p.account_id=?",
            (bill_id, self._sys["till"])).fetchone()[0]

    def save_bill(self, bill: Bill) -> int:
        amount = money.parse_money(bill.amount)
        if self._category_kind(bill.account_id) != "out":
            raise BooksError("Pick a money-out category for the bill.")
        self.contact(bill.contact_id)
        if bill.due_date and bill.due_date < bill.date:
            raise BooksError("The due date can't be before the bill date.")
        if bill.id is not None:
            old = self.bill(bill.id)
            if old.paid and amount < old.paid:
                raise BooksError(f"Payments of {money.plain(old.paid)} are already recorded, so the amount can't go "
                                 "below that.")
            if old.paid and bill.contact_id != old.contact_id:
                raise BooksError("This bill has payments recorded, so its supplier can't change.")
        vals = (bill.contact_id, bill.date, bill.due_date or "", _text(bill.reference), _text(bill.description),
                amount, bill.account_id)
        lines = [(bill.account_id, amount, bill.contact_id), (self._sys["you_owe"], -amount, bill.contact_id)]
        with self._write() as c:
            if bill.id is None:
                bill.id = c.execute("INSERT INTO bills(contact_id, date, due_date, reference, description, amount, "
                                    "account_id) VALUES (?,?,?,?,?,?,?)", vals).lastrowid
                tx = None
            else:
                c.execute("UPDATE bills SET contact_id=?, date=?, due_date=?, reference=?, description=?, amount=?, "
                          "account_id=? WHERE id=?", vals + (bill.id,))
                r = c.execute("SELECT id FROM transactions WHERE bill_id=? AND kind='bill'", (bill.id,)).fetchone()
                tx = r[0] if r else None
            self._post("bill", bill.date, lines, bill.contact_id, _text(bill.description), bill_id=bill.id, tx_id=tx)
        return bill.id

    def bill(self, bill_id: int) -> Bill:
        r = self.con.execute("SELECT b.*, c.name AS cname FROM bills b JOIN contacts c ON c.id=b.contact_id "
                             "WHERE b.id=?", (bill_id,)).fetchone()
        if not r:
            raise BooksError("That bill isn't in this ledger any more.")
        return Bill(r["contact_id"], r["date"], r["amount"], r["account_id"], r["reference"], r["description"],
                    r["due_date"], r["id"], r["cname"], self._paid_on_bill(bill_id))

    def bills(self, contact_id: int | None = None, open_only: bool = False) -> list[Bill]:
        q, args = "SELECT id FROM bills", []
        if contact_id is not None:
            q, args = q + " WHERE contact_id=?", [contact_id]
        out = [self.bill(r[0]) for r in self.con.execute(q + " ORDER BY date DESC, id DESC", args)]
        return [b for b in out if b.balance > 0] if open_only else out

    def delete_bill(self, bill_id: int) -> None:
        with self._write() as c:
            c.execute("DELETE FROM bills WHERE id=?", (bill_id,))

    def record_bill_payment(self, bill_id: int, date: str, amount: int, note: str = "") -> int:
        b = self.bill(bill_id)
        amount = money.parse_money(amount)
        if amount > b.balance:
            raise BooksError(f"That's more than is still owed on this bill ({money.plain(b.balance)}).")
        lines = [(self._sys["you_owe"], amount, b.contact_id), (self._sys["till"], -amount, b.contact_id)]
        with self._write():
            return self._post("payment_out", date, lines, b.contact_id, _text(note), bill_id=bill_id)

    def mark_bill_paid(self, bill_id: int, date: str) -> int | None:
        b = self.bill(bill_id)
        return self.record_bill_payment(bill_id, date, b.balance) if b.balance > 0 else None

    def mark_bill_unpaid(self, bill_id: int) -> None:
        with self._write() as c:
            c.execute("DELETE FROM transactions WHERE bill_id=? AND kind='payment_out'", (bill_id,))

    # ------------------------------------------------------------------ dashboard numbers
    def counts(self) -> dict:
        q = lambda t: self.con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]  # noqa: E731
        return {"contacts": q("contacts"), "invoices": q("invoices"), "bills": q("bills"),
                "transactions": q("transactions")}
