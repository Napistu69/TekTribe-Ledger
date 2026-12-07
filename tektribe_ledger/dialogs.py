"""Every form window: money in/out, people, invoices, tab charges, payments, bills, categories, CSV import,
Settings and About. Each one validates in plain words and keeps the window open on a mistake."""
from __future__ import annotations

import os
import sys
import tkinter as tk
from decimal import Decimal
from tkinter import filedialog, ttk

from . import (APP_COPYRIGHT, APP_LICENSE, APP_NAME, APP_VERSION, URL_GITHUB, URL_OVERSEER, config, dates,
               importer, money, scaling)
from . import theme as T
from .db import CONTACT_KINDS, Bill, BooksError, Contact, Invoice, Line
from .scaling import px
from .settings import FONT_SIZE_MAX, FONT_SIZE_MIN, SUGGESTED_PAYMENT_NOTE, Settings
from .ui import FONT_CHOICES, Dialog, Tree, combo, entry, label, text_box, text_value
from .widgets import FlatButton, Link, ScrollArea, logo_image

KIND_LABELS = {"customer": "Customer", "supplier": "Supplier", "both": "Customer and supplier"}
NO_ONE = "(no one)"


def _cat_names(app, kind) -> dict[str, int]:
    return {r["name"]: r["id"] for r in app.books.categories(kind)}


def _person_names(app, kind=None) -> list[str]:
    return [c.name for c in app.books.contacts(kind)]


class MoneyDialog(Dialog):
    """Money in or money out (a sale, a donation, rent, stock...)."""

    def __init__(self, app, kind: str, row=None):
        self.kind, self.row = kind, row
        title = ("Change " if row else "") + ("money in" if kind == "in" else "money out")
        super().__init__(app, title[0].upper() + title[1:])
        f = app.fonts.body
        self.cats = _cat_names(app, kind)
        self.v_date = tk.StringVar(value=row.date if row else dates.today())
        self.v_amount = tk.StringVar(value=money.plain(abs(row.amount)) if row else "")
        default_cat = "Sales" if kind == "in" else "Stock & supplies"
        cat = app.books.category_name(row.category_id) if row and row.category_id else default_cat
        self.v_cat = tk.StringVar(value=cat if cat in self.cats else next(iter(self.cats), ""))
        self.v_who = tk.StringVar(value=row.contact_name if row and row.contact_name else NO_ONE)
        self.v_note = tk.StringVar(value=row.note if row else "")
        e_amount = entry(self.body, self.v_amount, f, 14)
        self.grid_row(0, "Date", entry(self.body, self.v_date, f, 14), hint="year-month-day, or 'today'")
        self.grid_row(1, f"Amount ({app.settings.currency})", e_amount)
        self.grid_row(2, "Category", combo(self.body, self.v_cat, self.cats, f))
        self.grid_row(3, "Who it's with", combo(self.body, self.v_who, [NO_ONE] + _person_names(app), f, editable=True),
                      hint="type a new name to add them")
        self.grid_row(4, "Note", entry(self.body, self.v_note, f, 34))
        self.show(e_amount)

    def save(self):
        d = dates.parse_date(self.v_date.get())
        amount = money.parse_money(self.v_amount.get(), self.app.settings.currency)
        if self.v_cat.get() not in self.cats:
            raise BooksError("Pick a category.")
        who = self.app.contact_for(self.v_who.get(), "customer" if self.kind == "in" else "supplier")
        return self.app.books.record_money(self.kind, d, amount, self.cats[self.v_cat.get()], who, self.v_note.get(),
                                           tx_id=self.row.tx_id if self.row else None)


class StartingCashDialog(Dialog):
    """What was in the till and bank on the day this ledger starts, so 'In the till & bank' is right."""

    def __init__(self, app):
        super().__init__(app, "Starting cash")
        f = app.fonts.body
        d, amt = app.books.starting_cash()
        label(self.body, "How much was in the till and the bank when you started this ledger?\n"
              "Type 0 to remove it.", f).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, px(6)))
        self.v_date = tk.StringVar(value=d or dates.today())
        self.v_amount = tk.StringVar(value=money.plain(amt))
        e = entry(self.body, self.v_amount, f, 14)
        self.grid_row(1, "On this date", entry(self.body, self.v_date, f, 14))
        self.grid_row(2, f"Amount ({app.settings.currency})", e)
        self.show(e)

    def save(self):
        self.app.books.set_starting_cash(dates.parse_date(self.v_date.get()),
                                         money.parse_money(self.v_amount.get(), self.app.settings.currency,
                                                           allow_negative=True, allow_zero=True))
        return True


class ContactDialog(Dialog):
    def __init__(self, app, contact: Contact | None = None, kind="customer"):
        self.contact = contact or Contact("", kind)
        super().__init__(app, "Change person" if contact else "Add a person or business")
        f = app.fonts.body
        c = self.contact
        self.v_name = tk.StringVar(value=c.name)
        self.v_kind = tk.StringVar(value=KIND_LABELS[c.kind])
        self.v_phone, self.v_email = tk.StringVar(value=c.phone), tk.StringVar(value=c.email)
        e = entry(self.body, self.v_name, f, 34)
        self.grid_row(0, "Name", e)
        self.grid_row(1, "They are a", combo(self.body, self.v_kind, KIND_LABELS.values(), f))
        self.grid_row(2, "Phone", entry(self.body, self.v_phone, f, 24))
        self.grid_row(3, "Email", entry(self.body, self.v_email, f, 34))
        self.t_address = self.grid_row(4, "Address", text_box(self.body, f, 3, 34, c.address))
        self.t_notes = self.grid_row(5, "Notes", text_box(self.body, f, 3, 34, c.notes))
        self.show(e)

    def save(self):
        c = self.contact
        c.name, c.phone, c.email = self.v_name.get(), self.v_phone.get(), self.v_email.get()
        c.kind = {v: k for k, v in KIND_LABELS.items()}[self.v_kind.get()]
        c.address, c.notes = text_value(self.t_address), text_value(self.t_notes)
        return self.app.books.save_contact(c)


class PaymentDialog(Dialog):
    """Record money received for an invoice / a tab, or paid out for a bill."""

    def __init__(self, app, title: str, owed: int, on_save, intro: str = ""):
        self.on_save = on_save
        super().__init__(app, title, "Record payment")
        f = app.fonts.body
        if intro:
            label(self.body, intro, app.fonts.body).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, px(6)))
        self.v_date = tk.StringVar(value=dates.today())
        self.v_amount = tk.StringVar(value=money.plain(owed))
        self.v_note = tk.StringVar()
        e = entry(self.body, self.v_amount, f, 14)
        self.grid_row(1, "Date", entry(self.body, self.v_date, f, 14))
        self.grid_row(2, f"Amount ({app.settings.currency})", e, hint=f"still owed: {app.fmt(owed)}")
        self.grid_row(3, "Note", entry(self.body, self.v_note, f, 30))
        self.show(e)

    def save(self):
        return self.on_save(dates.parse_date(self.v_date.get()),
                            money.parse_money(self.v_amount.get(), self.app.settings.currency), self.v_note.get())


class TabChargeDialog(Dialog):
    """Quick 'put it on the tab': one line, numbered like an invoice so it can still be printed."""

    def __init__(self, app, contact_id: int | None = None):
        super().__init__(app, "Add to a tab", "Add to tab")
        f = app.fonts.body
        self.cats = _cat_names(app, "in")
        name = app.books.contact(contact_id).name if contact_id else ""
        self.v_who = tk.StringVar(value=name)
        self.v_date = tk.StringVar(value=dates.today())
        self.v_what = tk.StringVar()
        self.v_amount = tk.StringVar()
        self.v_cat = tk.StringVar(value="Sales" if "Sales" in self.cats else next(iter(self.cats), ""))
        self.grid_row(0, "Whose tab", combo(self.body, self.v_who, _person_names(app, "customer"), f, editable=True),
                      hint="type a new name to start a tab")
        self.grid_row(1, "Date", entry(self.body, self.v_date, f, 14))
        e = entry(self.body, self.v_what, f, 34)
        self.grid_row(2, "What for", e)
        self.grid_row(3, f"Amount ({app.settings.currency})", entry(self.body, self.v_amount, f, 14))
        self.grid_row(4, "Category", combo(self.body, self.v_cat, self.cats, f))
        self.show(e if name else None)

    def save(self):
        if not self.v_who.get().strip():
            raise BooksError("Type whose tab this goes on.")
        if not self.v_what.get().strip():
            raise BooksError("Type what it's for, like \u201cbread and milk\u201d.")
        d = dates.parse_date(self.v_date.get())
        amount = money.parse_money(self.v_amount.get(), self.app.settings.currency)
        cid = self.app.contact_for(self.v_who.get(), "customer")
        self.app.books.add_to_tab(cid, d, self.v_what.get(), amount, self.cats[self.v_cat.get()])
        self.app.selected_tab = cid
        return cid


class BillDialog(Dialog):
    def __init__(self, app, bill: Bill | None = None):
        self.bill = bill
        super().__init__(app, "Change bill" if bill else "New bill to pay")
        f = app.fonts.body
        self.cats = _cat_names(app, "out")
        b = bill
        self.v_who = tk.StringVar(value=b.contact_name if b else "")
        self.v_date = tk.StringVar(value=b.date if b else dates.today())
        self.v_due = tk.StringVar(value=b.due_date if b else "")
        self.v_ref = tk.StringVar(value=b.reference if b else "")
        self.v_what = tk.StringVar(value=b.description if b else "")
        self.v_amount = tk.StringVar(value=money.plain(b.amount) if b else "")
        cat = app.books.category_name(b.account_id) if b else "Stock & supplies"
        self.v_cat = tk.StringVar(value=cat if cat in self.cats else next(iter(self.cats), ""))
        e = combo(self.body, self.v_who, _person_names(app, "supplier"), f, editable=True)
        self.grid_row(0, "Supplier", e, hint="type a new name to add them")
        self.grid_row(1, "Bill date", entry(self.body, self.v_date, f, 14))
        self.grid_row(2, "Pay by", entry(self.body, self.v_due, f, 14), hint="optional")
        self.grid_row(3, "Their bill number", entry(self.body, self.v_ref, f, 20), hint="optional")
        self.grid_row(4, "What for", entry(self.body, self.v_what, f, 34))
        self.grid_row(5, f"Amount ({app.settings.currency})", entry(self.body, self.v_amount, f, 14))
        self.grid_row(6, "Category", combo(self.body, self.v_cat, self.cats, f))
        self.show(e)

    def save(self):
        if not self.v_who.get().strip():
            raise BooksError("Type who the bill is from.")
        d = dates.parse_date(self.v_date.get())
        due = dates.parse_date(self.v_due.get()) if self.v_due.get().strip() else ""
        amount = money.parse_money(self.v_amount.get(), self.app.settings.currency)
        if self.v_cat.get() not in self.cats:
            raise BooksError("Pick a category.")
        cid = self.app.contact_for(self.v_who.get(), "supplier")
        b = Bill(cid, d, amount, self.cats[self.v_cat.get()], self.v_ref.get(), self.v_what.get(), due,
                 self.bill.id if self.bill else None)
        return self.app.books.save_bill(b)


class InvoiceDialog(Dialog):
    """Invoice with line items, tax, a payment note ('no card fees') and live totals."""

    def __init__(self, app, inv: Invoice | None = None, contact_id: int | None = None):
        self.inv = inv
        super().__init__(app, f"Invoice {inv.number}" if inv else "New invoice", "Save",
                         extra_buttons=[("Save and make PDF", self.save_and_pdf)])
        f = app.fonts.body
        s = app.settings
        self.cats = _cat_names(app, "in")
        self.cat_names = {v: k for k, v in self.cats.items()}
        top = tk.Frame(self.body, bg=T.VOID_PANEL)
        top.pack(fill="x")
        cname = inv.contact_name if inv else (app.books.contact(contact_id).name if contact_id else "")
        self.v_who = tk.StringVar(value=cname)
        self.v_number = tk.StringVar(value=inv.number if inv else app.books.next_invoice_number())
        self.v_date = tk.StringVar(value=inv.date if inv else dates.today())
        self.v_due = tk.StringVar(value=inv.due_date if inv else "")
        self.v_tax = tk.StringVar(value=money.fmt_qty(inv.tax_rate) if inv else s.default_tax)
        self.v_note = tk.StringVar(value=inv.payment_note if inv else s.payment_note)
        e_who = combo(top, self.v_who, _person_names(app, "customer"), f, 30, editable=True)
        self.grid_row(0, "Customer", e_who, top, hint="type a new name to add them")
        self.grid_row(1, "Invoice number", entry(top, self.v_number, f, 14), top)
        self.grid_row(2, "Date", entry(top, self.v_date, f, 14), top)
        self.grid_row(3, "Pay by", entry(top, self.v_due, f, 14), top, hint="optional")
        self.grid_row(4, "Tax %", entry(top, self.v_tax, f, 8), top, hint="0 if you don't charge tax")

        label(self.body, "WHAT THEY'RE PAYING FOR", app.fonts.head, muted=True).pack(fill="x", pady=(px(10), px(4)))
        heads = tk.Frame(self.body, bg=T.VOID_PANEL)
        heads.pack(fill="x")
        self.line_frame = tk.Frame(self.body, bg=T.VOID_PANEL)
        self.line_frame.pack(fill="x")
        self.cols = [("Description", 34), ("Qty", 6), (f"Price ({s.currency})", 10), ("Category", 16), ("Amount", 12)]
        for i, (h, w) in enumerate(self.cols):
            label(self.line_frame, h, app.fonts.small, muted=True).grid(row=0, column=i, sticky="w", padx=(0, px(6)))
        self.lines: list[dict] = []
        for l in (inv.lines if inv else [None]):
            self.add_line(l)
        FlatButton(self.body, "+ Add a line", self.add_line, "ghost", app.fonts.body).pack(anchor="w", pady=px(4))

        self.totals = label(self.body, "", app.fonts.bold)
        self.totals.pack(fill="x", anchor="e", pady=(px(4), px(8)))
        bottom = tk.Frame(self.body, bg=T.VOID_PANEL)
        bottom.pack(fill="x")
        self.grid_row(0, "Payment note", entry(bottom, self.v_note, f, 52), bottom)
        FlatButton(bottom, "Use \u201cno card fees\u201d note", lambda: self.v_note.set(SUGGESTED_PAYMENT_NOTE),
                   "ghost", app.fonts.small).grid(row=1, column=1, sticky="w")
        self.t_notes = self.grid_row(2, "Notes", text_box(bottom, f, 2, 52, inv.notes if inv else ""), bottom)
        self.v_tax.trace_add("write", lambda *_: self.refresh_totals())
        self.refresh_totals()
        self.pdf_path = None
        self.show(e_who if not cname else None)

    def add_line(self, line: Line | None = None):
        f = self.app.fonts.body
        self._row = getattr(self, "_row", 0) + 1
        row = self._row
        v = {"desc": tk.StringVar(value=line.description if line else ""),
             "qty": tk.StringVar(value=money.fmt_qty(line.qty) if line else "1"),
             "price": tk.StringVar(value=money.plain(line.unit_cents) if line else ""),
             "cat": tk.StringVar(value=self.cat_names.get(line.account_id, "") if line else
                                 ("Sales" if "Sales" in self.cats else next(iter(self.cats), "")))}
        widgets = [entry(self.line_frame, v["desc"], f, 34), entry(self.line_frame, v["qty"], f, 6),
                   entry(self.line_frame, v["price"], f, 10), combo(self.line_frame, v["cat"], self.cats, f, 14)]
        total = label(self.line_frame, "", f, width=12, anchor="e")
        widgets.append(total)
        rec = dict(v, widgets=widgets, total=total)
        remove = FlatButton(self.line_frame, "\u00d7", lambda: self.remove_line(rec), "ghost", f, padx=8, pady=2)
        widgets.append(remove)
        for i, w in enumerate(widgets):
            w.grid(row=row, column=i, sticky="ew", padx=(0, px(6)), pady=px(2))
        self.line_frame.columnconfigure(0, weight=1)
        for k in ("qty", "price"):
            v[k].trace_add("write", lambda *_: self.refresh_totals())
        self.lines.append(rec)
        self.refresh_totals()
        if self._watching:              # a line added after the form opened is a change, and is watched too
            self.watch([v])
            self.mark_dirty()
        return rec

    def remove_line(self, rec):
        for w in rec["widgets"]:
            w.destroy()
        self.lines.remove(rec)
        self.refresh_totals()
        self.mark_dirty()

    def collect_lines(self, strict=True) -> list[Line]:
        out = []
        for n, rec in enumerate(self.lines, start=1):
            desc, qty, price = rec["desc"].get().strip(), rec["qty"].get(), rec["price"].get()
            if not desc and not price.strip():
                continue                      # an empty spare line is ignored
            try:
                q = money.parse_qty(qty)
                p = money.parse_money(price, self.app.settings.currency, allow_zero=True)
            except money.MoneyError as exc:
                if strict:
                    raise money.MoneyError(f"Line {n}: {exc}") from None
                continue
            if strict and not desc:
                raise BooksError(f"Line {n} needs a description.")
            out.append(Line(desc, q, p, self.cats.get(rec["cat"].get(), 0)))
        return out

    def refresh_totals(self):
        if not hasattr(self, "totals"):
            return
        lines = self.collect_lines(strict=False)
        for rec in self.lines:
            try:
                rec["total"].config(text=self.app.fmt(money.line_total(money.parse_qty(rec["qty"].get()),
                                    money.parse_money(rec["price"].get(), self.app.settings.currency, allow_zero=True))))
            except money.MoneyError:
                rec["total"].config(text="")
        try:
            rate = money.parse_rate(self.v_tax.get())
        except money.MoneyError:
            rate = Decimal(0)
        inv = Invoice(0, "", lines, tax_rate=rate)
        tax = f"   Tax {self.app.fmt(inv.tax)}" if inv.tax else ""
        self.totals.config(text=f"Subtotal {self.app.fmt(inv.subtotal)}{tax}   Total {self.app.fmt(inv.total)}")

    def save(self):
        if not self.v_who.get().strip():
            raise BooksError("Type who the invoice is for.")
        d = dates.parse_date(self.v_date.get())
        due = dates.parse_date(self.v_due.get()) if self.v_due.get().strip() else ""
        rate = money.parse_rate(self.v_tax.get())
        lines = self.collect_lines()
        cid = self.app.contact_for(self.v_who.get(), "customer")
        inv = Invoice(cid, d, lines, self.v_number.get(), due, rate, text_value(self.t_notes), self.v_note.get(),
                      self.inv.id if self.inv else None)
        iid = self.app.books.save_invoice(inv)
        self.saved_id = iid
        return iid

    def save_and_pdf(self, path: str | None = None):
        if self.ok():
            self.pdf_path = self.app.invoice_to_pdf(self.saved_id, path)


class CategoriesDialog(Dialog):
    edits_ledger = False        # Add / Rename / Remove each save at once

    def __init__(self, app):
        super().__init__(app, "Categories", "Done", cancel=False)
        f = app.fonts
        self.trees = {}
        for col, (kind, title) in enumerate((("in", "Money in"), ("out", "Money out"))):
            box = tk.Frame(self.body, bg=T.VOID_PANEL)
            box.grid(row=0, column=col, sticky="nsew", padx=(0, px(14)) if col == 0 else 0)
            label(box, title.upper(), f.head, muted=True).pack(fill="x")
            tree = Tree(box, [("name", "Category", 220, "w")], f, height=9)
            tree.pack(fill="both", expand=True, pady=px(4))
            row = tk.Frame(box, bg=T.VOID_PANEL)
            row.pack(fill="x")
            FlatButton(row, "Add", lambda k=kind: self.add(k), "secondary", f.body).pack(side="left")
            FlatButton(row, "Rename", lambda k=kind: self.rename(k), "secondary", f.body).pack(side="left", padx=px(6))
            FlatButton(row, "Remove", lambda k=kind: self.remove(k), "secondary", f.body).pack(side="left")
            self.trees[kind] = tree
        self.v_name = tk.StringVar()
        nrow = tk.Frame(self.body, bg=T.VOID_PANEL)
        nrow.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(px(10), 0))
        label(nrow, "Name", f.body, muted=True).pack(side="left", padx=(0, px(8)))
        entry(nrow, self.v_name, f.body, 30).pack(side="left", fill="x", expand=True)
        label(self.body, "Type a name, then Add or Rename. A category that's been used is hidden instead of deleted, "
              "so old records keep it.", f.small, muted=True, wraplength=px(520)).grid(
            row=2, column=0, columnspan=2, sticky="w", pady=(px(6), 0))
        self.fill()
        self.show()

    def fill(self):
        for kind, tree in self.trees.items():
            tree.fill([(r["id"], (r["name"],), ()) for r in self.app.books.categories(kind)])

    def add(self, kind):
        try:
            self.app.books.add_category(self.v_name.get(), kind)
            self.v_name.set("")
            self.fail("")
        except BooksError as exc:
            self.fail(str(exc))
        self.fill()

    def rename(self, kind):
        iid = self.trees[kind].selected()
        if not iid:
            return self.fail("Pick a category in the list first.")
        try:
            self.app.books.rename_category(int(iid), self.v_name.get())
            self.fail("")
        except BooksError as exc:
            self.fail(str(exc))
        self.fill()

    def remove(self, kind):
        iid = self.trees[kind].selected()
        if not iid:
            return self.fail("Pick a category in the list first.")
        how = self.app.books.remove_category(int(iid))
        self.fail("Hidden (it's used in past records)." if how == "hidden" else "")
        self.fill()


class ImportDialog(Dialog):
    """Bring in people or money rows from a CSV: pick the file, match columns, check, import."""
    starts_dirty = True         # the rows aren't in the ledger until you press Import

    def __init__(self, app, what: str, path: str):
        self.what = what
        self.data = importer.read_csv(path)
        super().__init__(app, "Import people" if what == "contacts" else "Import money in & out", "Import")
        f = app.fonts
        label(self.body, f"{os.path.basename(path)}: {len(self.data.rows):,} rows. Match each item to a column "
              "in your file. Nothing is added unless every row is fine.", f.body, wraplength=px(640)).pack(fill="x")
        cols = [(f"c{i}", h or f"Column {i + 1}", 120, "w") for i, h in enumerate(self.data.header)]
        prev = Tree(self.body, cols, f, height=5)
        prev.pack(fill="x", pady=px(8))
        prev.fill([(n, r, ()) for n, r in enumerate(self.data.rows[:8])])
        grid = tk.Frame(self.body, bg=T.VOID_PANEL)
        grid.pack(fill="x")
        fields = importer.CONTACT_FIELDS if what == "contacts" else importer.MONEY_FIELDS
        guess = importer.guess_mapping(self.data.header, fields)
        self.choices = ["(not in my file)"] + [h or f"Column {i + 1}" for i, h in enumerate(self.data.header)]
        self.vars = {}
        for n, key in enumerate(fields):
            v = tk.StringVar(value=self.choices[guess[key] + 1] if guess[key] is not None else self.choices[0])
            self.vars[key] = v
            self.grid_row(n, importer.FIELD_LABELS[key], combo(grid, v, self.choices, f.body, 30), grid)
        n = len(fields)
        if what == "money":
            self.v_order = tk.StringVar(value="year-month-day")
            self.grid_row(n, "Dates are written", combo(grid, self.v_order, ["year-month-day", "month/day/year",
                                                                             "day/month/year"], f.body, 30), grid)
        else:
            self.v_kind = tk.StringVar(value=KIND_LABELS["customer"])
            self.grid_row(n, "If no type column, they are", combo(grid, self.v_kind, KIND_LABELS.values(), f.body, 30),
                          grid)
        self.report = None
        self.show()

    def mapping(self) -> dict:
        return {k: (self.choices.index(v.get()) - 1 if self.choices.index(v.get()) > 0 else None)
                for k, v in self.vars.items()}

    def save(self):
        if self.what == "contacts":
            kind = {v: k for k, v in KIND_LABELS.items()}[self.v_kind.get()]
            res = importer.import_contacts(self.app.books, self.data, self.mapping(), kind)
        else:
            order = {"year-month-day": "YMD", "month/day/year": "MDY", "day/month/year": "DMY"}[self.v_order.get()]
            res = importer.import_money(self.app.books, self.data, self.mapping(), order)
        self.report = res
        if res.problems:
            more = f"\n...and {len(res.problems) - 6} more" if len(res.problems) > 6 else ""
            raise BooksError("Nothing was imported. Please fix these rows and try again:\n" +
                             "\n".join(res.problems[:6]) + more)
        self.app.status(f"Imported {res.added:,} rows" + (f", skipped {res.skipped:,}" if res.skipped else "") + ".")
        return res


# -------------------------------------------------------------------------------------------- Settings
class SettingsDialog(Dialog):
    edits_ledger = False        # settings live in the settings file, not the ledger

    def __init__(self, app):
        super().__init__(app, "Settings", "Save")
        s = app.settings
        f = app.fonts
        scroll = ScrollArea(self.body, bg=T.VOID_PANEL)
        scroll.pack(fill="both", expand=True)
        b = scroll.body
        self.v = {k: tk.StringVar(value=str(getattr(s, k))) for k in (
            "shop_name", "shop_phone", "shop_email", "shop_extra", "invoice_footer", "logo_path", "payment_note",
            "currency", "paper", "default_tax", "default_ledger")}
        self.v_theme = tk.StringVar(value=T.PRESETS[s.theme]["label"])
        self.v_font = tk.StringVar(value=s.font_family or "Automatic (Segoe UI)")
        self.v_size = tk.StringVar(value=str(s.font_size))
        self.v_scale = tk.StringVar(value=Settings.scale_label(s.ui_scale))
        self.v_updates = tk.BooleanVar(value=s.check_updates_on_start)

        def section(title, row):
            label(b, title.upper(), f.head, muted=True).grid(row=row, column=0, columnspan=3, sticky="w",
                                                             pady=(px(12) if row else 0, px(4)))

        r = 0
        section("Your shop (printed on invoices)", r)
        rows = [("shop_name", "Shop name"), ("shop_phone", "Phone"), ("shop_email", "Email"),
                ("shop_extra", "Extra line"), ("invoice_footer", "Thank-you line")]
        for key, text in rows[:1]:
            r += 1
            self.grid_row(r, text, entry(b, self.v[key], f.body, 40), b)
        r += 1
        self.t_address = self.grid_row(r, "Address", text_box(b, f.body, 3, 40, s.shop_address), b)
        for key, text in rows[1:]:
            r += 1
            self.grid_row(r, text, entry(b, self.v[key], f.body, 40), b,
                          hint="tax number, website..." if key == "shop_extra" else "")
        r += 1
        logo_row = tk.Frame(b, bg=T.VOID_PANEL)
        entry(logo_row, self.v["logo_path"], f.body, 32).pack(side="left", fill="x", expand=True)
        FlatButton(logo_row, "Choose...", self.pick_logo, "secondary", f.small).pack(side="left", padx=(px(6), 0))
        self.grid_row(r, "Logo (PNG or JPG)", logo_row, b, hint="optional")
        r += 1
        self.grid_row(r, "Payment note", entry(b, self.v["payment_note"], f.body, 40), b,
                      hint="shown on new invoices")
        r += 1
        FlatButton(b, "Use \u201cno card fees\u201d note", lambda: self.v["payment_note"].set(SUGGESTED_PAYMENT_NOTE),
                   "ghost", f.small).grid(row=r, column=1, sticky="w")
        r += 1
        section("Money", r)
        r += 1
        self.grid_row(r, "Currency symbol", entry(b, self.v["currency"], f.body, 6), b, hint="$, €, £, ₦, R...")
        r += 1
        self.grid_row(r, "Usual tax %", entry(b, self.v["default_tax"], f.body, 8), b, hint="0 for none")
        r += 1
        self.grid_row(r, "Invoice paper", combo(b, self.v["paper"], ["Letter", "A4"], f.body, 10), b)
        r += 1
        section("Ledger file", r)
        r += 1
        bk = tk.Frame(b, bg=T.VOID_PANEL)
        entry(bk, self.v["default_ledger"], f.body, 32).pack(side="left", fill="x", expand=True)
        FlatButton(bk, "Use the open one", self.use_current, "secondary", f.small).pack(side="left", padx=(px(6), 0))
        self.grid_row(r, "Open at start", bk, b)
        r += 1
        section("Look", r)
        r += 1
        self.grid_row(r, "Colour theme", combo(b, self.v_theme, [p["label"] for p in T.PRESETS.values()], f.body, 30), b)
        r += 1
        fonts = ["Automatic (Segoe UI)"] + [x for x in FONT_CHOICES]
        self.grid_row(r, "Font", combo(b, self.v_font, fonts, f.body, 30), b)
        r += 1
        self.grid_row(r, "Text size", ttk.Spinbox(b, textvariable=self.v_size, from_=FONT_SIZE_MIN, to=FONT_SIZE_MAX,
                                                  width=6, font=f.body), b)
        r += 1
        self.grid_row(r, "Screen scale", combo(b, self.v_scale, Settings.scale_choices(), f.body, 30), b,
                      hint="Auto suits 4K screens")
        r += 1
        section("Updates", r)
        r += 1
        ttk.Checkbutton(b, text="Check GitHub for a new version when the app starts (off by default)",
                        variable=self.v_updates).grid(row=r, column=0, columnspan=3, sticky="w")
        r += 1
        label(b, "The only time the app goes online. It sends nothing about you or your ledger.", f.small,
              muted=True).grid(row=r, column=0, columnspan=3, sticky="w")
        r += 1
        links = tk.Frame(b, bg=T.VOID_PANEL)
        links.grid(row=r, column=0, columnspan=3, sticky="w", pady=(px(12), 0))
        FlatButton(links, "Check now", app.check_updates, "secondary", f.small).pack(side="left", padx=(0, px(12)))
        Link(links, "GitHub: " + URL_GITHUB.split("github.com/")[1], URL_GITHUB, f.body, bg=T.VOID_PANEL).pack(side="left")
        Link(links, "overseer.ae", URL_OVERSEER, f.body, bg=T.VOID_PANEL).pack(side="left", padx=(px(14), 0))
        self.win.update_idletasks()
        w = min(b.winfo_reqwidth() + px(40), scaling.work_area(app.root)[2] - px(80))
        h = min(b.winfo_reqheight() + px(20), int(scaling.work_area(app.root)[3] * 0.62))
        scroll.canvas.configure(width=w, height=h)
        self.show()

    def pick_logo(self):
        p = filedialog.askopenfilename(parent=self.win, title="Choose a logo",
                                       filetypes=[("Pictures", "*.png *.jpg *.jpeg"), ("All files", "*.*")])
        if p:
            self.v["logo_path"].set(p)

    def use_current(self):
        if self.app.books:
            self.v["default_ledger"].set(self.app.books.path)

    def save(self):
        s = self.app.settings.from_dict(self.app.settings.to_dict())
        for k, v in self.v.items():
            setattr(s, k, v.get().strip())
        s.shop_address = text_value(self.t_address)
        if not s.currency:
            raise BooksError("Type a currency symbol (it can be letters, like R or Kr).")
        money.parse_rate(s.default_tax)
        try:
            s.font_size = min(FONT_SIZE_MAX, max(FONT_SIZE_MIN, int(self.v_size.get())))
        except ValueError:
            raise BooksError("Text size must be a whole number.") from None
        s.font_family = "" if self.v_font.get().startswith("Automatic") else self.v_font.get()
        s.theme = next(k for k, p in T.PRESETS.items() if p["label"] == self.v_theme.get())
        s.ui_scale = Settings.parse_scale(self.v_scale.get())
        s.check_updates_on_start = bool(self.v_updates.get())
        s = Settings.from_dict(s.to_dict())
        self.app.apply_settings(s)
        return s


class AboutDialog(Dialog):
    edits_ledger = False

    def __init__(self, app):
        super().__init__(app, "About", "Close", extra_buttons=[("Copy details", self.copy)], cancel=False)
        f = app.fonts
        top = tk.Frame(self.body, bg=T.VOID_PANEL)
        top.pack(fill="x")
        self.logo = logo_image(px(72), master=self.win)
        if self.logo:
            tk.Label(top, image=self.logo, bg=T.VOID_PANEL).pack(side="left", padx=(0, px(14)))
        txt = tk.Frame(top, bg=T.VOID_PANEL)
        txt.pack(side="left", fill="x")
        label(txt, APP_NAME, f.title).pack(anchor="w")
        label(txt, f"Version {APP_VERSION}", f.body, muted=True).pack(anchor="w")
        label(self.body, "Free bookkeeping, invoices and community tabs for small shops. Built for the Tribe; "
              "asks nothing in return. No account, no cloud, no tracking, no paywall. Your ledger is one file on "
              "this PC, and Export everything gives you all of it as plain CSV at any time.",
              f.body, wraplength=px(520)).pack(fill="x", pady=(px(12), px(8)))
        grid = tk.Frame(self.body, bg=T.VOID_PANEL)
        grid.pack(fill="x")
        rows = self.rows()
        for i, (k, v) in enumerate(rows):
            label(grid, k, f.small, muted=True).grid(row=i, column=0, sticky="nw", padx=(0, px(14)), pady=px(1))
            label(grid, v, f.small, wraplength=px(400)).grid(row=i, column=1, sticky="w", pady=px(1))
        links = tk.Frame(self.body, bg=T.VOID_PANEL)
        links.pack(fill="x", pady=(px(12), 0))
        Link(links, "GitHub: " + URL_GITHUB.split("github.com/")[1], URL_GITHUB, f.body, bg=T.VOID_PANEL).pack(anchor="w")
        Link(links, "overseer.ae", URL_OVERSEER, f.body, bg=T.VOID_PANEL).pack(anchor="w", pady=(px(2), 0))
        self.show()

    def rows(self):
        app = self.app
        return [("Licence", f"{APP_LICENSE} · {APP_COPYRIGHT}"),
                ("Built with", "Python and Tk · ReportLab (BSD) for PDFs · Pillow (MIT-CMU) · DejaVu fonts (free licence)"),
                ("Ledger file", app.books.path if app.books else "none open"),
                ("Settings file", config.config_path()),
                ("Display", app.display_summary())]

    def copy(self):
        text = "\n".join([f"{APP_NAME} {APP_VERSION}"] + [f"{k}: {v}" for k, v in self.rows()] +
                         [f"Python {sys.version.split()[0]}, Tk {tk.TkVersion}"])
        self.win.clipboard_clear()
        self.win.clipboard_append(text)

    def save(self):
        return True
