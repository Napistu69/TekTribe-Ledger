"""Every form: money in/out, starting cash, people, payments, tab charges, bills, invoices, categories, CSV import.

Forms are glass panels drawn inside the window over a dimmed backdrop (not separate windows), so they follow the
theme and the text size, and they reflow at big text: labels go above their fields, invoice lines wrap.
Each form checks what you typed in plain words and stays open on a mistake.

A form that writes to the ledger reports itself to the window as "not saved yet" from the first change you make
until it is saved or closed, so the Saved indicator never claims more than is in the file (same rule as 0.2.0)."""
from __future__ import annotations

import os
from decimal import Decimal

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QFontMetrics, QPainter
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QLineEdit, QPlainTextEdit, QScrollArea, QSizePolicy,
                               QVBoxLayout, QWidget)

from .. import dates, importer, money
from ..db import Bill, BooksError, Contact, Invoice, Line
from ..settings import SUGGESTED_PAYMENT_NOTE
from .parts import Col, FormRow, RecordTable, flow_box, labelled, plain, text_box
from .theme.flowlayout import FlowLayout
from .theme.layout import pad, px
from .theme.manager import css_color, manager
from .theme.widgets import FitCombo, GlassCombo, GlassPanel, button, icon_only, label

KIND_LABELS = {"customer": "Customer", "supplier": "Supplier", "both": "Customer and supplier"}
NO_ONE = "(no one)"


# ---- field helpers ----------------------------------------------------------------------------------------
def line(text: str = "", chars: int = 0, name: str = "") -> QLineEdit:
    e = QLineEdit(text)
    if chars:
        fm = QFontMetrics(manager().ui_font())
        e.setMinimumWidth(fm.horizontalAdvance("0" * chars) + px(40))
    if name:
        e.setAccessibleName(name)
    return e


def pick(items, current: str = "", editable: bool = False, name: str = "") -> QComboBox:
    """A drop-down. Editable ones (people) let you type a new name; they fill the row."""
    items = list(items)
    c = GlassCombo() if editable else FitCombo()
    c.addItems(items)
    if editable:
        c.setEditable(True)
        c.setInsertPolicy(QComboBox.NoInsert)
        c.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        c.setCurrentText(current)
    elif current in items:
        c.setCurrentIndex(items.index(current))
    if name:
        c.setAccessibleName(name)
    return c


def _cat_names(win, kind) -> dict[str, int]:
    return {r["name"]: r["id"] for r in win.books.categories(kind)}


def _person_names(win, kind=None) -> list[str]:
    return [c.name for c in win.books.contacts(kind)]


class _Scroll(QScrollArea):
    """Asks for its content's full height, so a short form is a short panel and a long one scrolls."""

    def sizeHint(self) -> QSize:
        w = self.widget()
        return QSize(super().sizeHint().width(), (w.sizeHint().height() if w else 0) + 2)

    def minimumSizeHint(self) -> QSize:
        return QSize(0, px(60))


# ---- the base form ----------------------------------------------------------------------------------------
class Form(QWidget):
    edits_ledger = True          # False for forms whose buttons save at once (categories)
    starts_dirty = False         # True when opening the form already means work is waiting (CSV import)
    wide = False

    def __init__(self, win, title: str, ok_text: str = "Save", extra_buttons=(), cancel: bool = True):
        super().__init__(win)
        self.win = win
        self.dirty = False
        self.done = False
        self.result = None
        self._watching = False
        self.title_text = title
        outer = QVBoxLayout(self)
        m = pad(24)
        outer.setContentsMargins(m, m, m, m)
        outer.addStretch(1)
        row = QHBoxLayout()
        row.addStretch(1)
        self.panel = GlassPanel("panel", 18)
        self.panel.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        row.addWidget(self.panel, 100)
        row.addStretch(1)
        outer.addLayout(row, 0)
        outer.addStretch(1)
        v = QVBoxLayout(self.panel)
        v.setContentsMargins(pad(26), pad(20), pad(26), pad(18))
        v.setSpacing(px(8))
        self.title = label(title, "h2", wrap=True)
        v.addWidget(self.title)
        inner = QWidget()
        self.body = QVBoxLayout(inner)
        self.body.setContentsMargins(0, 0, px(6), 0)
        self.body.setSpacing(px(4))
        self.scroll = _Scroll()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.viewport().setAutoFillBackground(False)
        self.scroll.setWidget(inner)
        v.addWidget(self.scroll, 1)
        self.error = label("", "dim", wrap=True)
        self.error.setStyleSheet(f"color: {css_color(manager().theme.danger).name()};")
        self.error.hide()
        v.addWidget(self.error)
        brow = FlowLayout(spacing=pad(10))
        self.buttons = []
        for text, cb in extra_buttons:
            b = button(text)
            b.clicked.connect(lambda _=False, c=cb: c())
            brow.addWidget(b)
            self.buttons.append(b)
        self.cancel_button = None
        if cancel:
            self.cancel_button = button("Cancel", "flat")
            self.cancel_button.clicked.connect(self.cancel)
            brow.addWidget(self.cancel_button)
            self.buttons.append(self.cancel_button)
        self.ok_button = button(ok_text, "primary")
        self.ok_button.clicked.connect(self.ok)
        brow.addWidget(self.ok_button)
        self.buttons.append(self.ok_button)
        for b in self.buttons:
            b.keep_full_text = True
        v.addSpacing(px(4))
        v.addLayout(brow)
        self.setFocusPolicy(Qt.StrongFocus)
        win.last_form = self

    # ---- building ------------------------------------------------------------------------------------
    def row(self, text: str, widget: QWidget, hint: str = "", into=None):
        (into or self.body).addWidget(FormRow(text, widget, hint))
        return widget

    def note(self, text: str, role: str = "dim"):
        lb = label(text, role, wrap=True)
        self.body.addWidget(lb)
        return lb

    def show_form(self, focus: QWidget | None = None):
        self.win.open_form(self)
        self._fit()
        self.show()
        self.raise_()
        self._watch()
        for e in self.findChildren(QLineEdit):
            e.returnPressed.connect(self.ok)
        (focus or self).setFocus()
        return self

    def _fit(self):
        host = self.width() or self.win.width()
        room = max(200, host - 2 * pad(24))
        want = px(980 if self.wide else 700)
        self.panel.setMaximumWidth(min(want, room))
        self.panel.setMinimumWidth(min(px(520), room))

    def resizeEvent(self, e):
        self._fit()
        super().resizeEvent(e)

    def paintEvent(self, ev):
        p = QPainter(self)
        p.fillRect(self.rect(), css_color(manager().theme.scrim))
        p.end()

    def mousePressEvent(self, e):
        e.accept()                  # clicks outside the panel do nothing (a half-typed form is never lost)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.cancel()
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter) and not isinstance(self.focusWidget(), QPlainTextEdit):
            self.ok()
        else:
            super().keyPressEvent(e)

    # ---- "not saved yet" tracking -----------------------------------------------------------------
    def _watch(self):
        if not self.edits_ledger:
            return
        self._watching = True
        self.watch(self)
        if self.starts_dirty:
            self.mark_dirty()

    def watch(self, root: QWidget):
        """Any typing or choice inside `root` marks the form changed."""
        if not self._watching:
            return
        widgets = [root] + root.findChildren(QWidget)
        for w in widgets:
            if isinstance(w, QComboBox):
                w.currentTextChanged.connect(self.mark_dirty)
                w.editTextChanged.connect(self.mark_dirty)
            elif isinstance(w, QLineEdit):
                w.textChanged.connect(self.mark_dirty)
            elif isinstance(w, QPlainTextEdit):
                w.textChanged.connect(self.mark_dirty)

    def mark_dirty(self, *_):
        if self._watching and not self.done and not self.dirty:
            self.dirty = True
            self._report(True)

    def _report(self, dirty: bool):
        self.win.form_changed(self, dirty)

    def fail(self, message: str):
        self.error.setText(message)
        self.error.setVisible(bool(message))

    # ---- saving ---------------------------------------------------------------------------------------
    def save(self):            # override
        return True

    def ok(self) -> bool:
        from ..dates import DateError
        from ..money import MoneyError
        if self.done:
            return False
        # Pressing Save hands the form to the write, which shows "Saving..." then "Saved". If the save is
        # refused or fails, the form is "not saved yet" again.
        waiting = self.dirty or self.starts_dirty
        if waiting:
            self._report(False)
        try:
            self.result = self.save()
        except (BooksError, DateError, MoneyError, ValueError) as exc:
            if waiting:
                self._report(True)
            self.fail(str(exc))
            return False
        except Exception:
            if waiting:
                self._report(True)
            raise
        self.close_form()
        self.win.after_change()
        return True

    def cancel(self):
        self.result = None
        self.close_form()

    def close_form(self):
        if self.done:
            return
        self.done = True
        if self.dirty or self.starts_dirty:
            self.dirty = False
            self._report(False)
        self.hide()
        self.win.form_closed(self)
        self.deleteLater()


# ---- the forms -----------------------------------------------------------------------------------------------
class MoneyForm(Form):
    """Money in or money out (a sale, a donation, rent, stock...)."""

    def __init__(self, win, kind: str, row=None):
        self.kind, self.row_ = kind, row
        title = ("Change " if row else "") + ("money in" if kind == "in" else "money out")
        super().__init__(win, title[0].upper() + title[1:])
        cur = win.settings.currency
        self.cats = _cat_names(win, kind)
        default_cat = "Sales" if kind == "in" else "Stock & supplies"
        cat = win.books.category_name(row.category_id) if row and row.category_id else default_cat
        cat = cat if cat in self.cats else next(iter(self.cats), "")
        self.e_date = self.row("Date", line(row.date if row else dates.today(), 10, "Date"), "year-month-day, or “today”")
        self.e_amount = self.row(f"Amount ({cur})", line(money.plain(abs(row.amount)) if row else "", 10, "Amount"))
        self.c_cat = self.row("Category", pick(self.cats, cat, name="Category"))
        self.c_who = self.row("Who it's with", pick([NO_ONE] + _person_names(win), row.contact_name if row and row.contact_name
                                                     else NO_ONE, editable=True, name="Who"), "type a new name to add them")
        self.e_note = self.row("Note", line(row.note if row else "", name="Note"))
        self.show_form(self.e_amount)

    def save(self):
        d = dates.parse_date(self.e_date.text())
        amount = money.parse_money(self.e_amount.text(), self.win.settings.currency)
        if self.c_cat.currentText() not in self.cats:
            raise BooksError("Pick a category.")
        who = self.win.contact_for(self.c_who.currentText(), "customer" if self.kind == "in" else "supplier")
        return self.win.books.record_money(self.kind, d, amount, self.cats[self.c_cat.currentText()], who,
                                           self.e_note.text(), tx_id=self.row_.tx_id if self.row_ else None)


class StartingCashForm(Form):
    """What was in the till and bank on the day this ledger starts, so 'In the till & bank' is right."""

    def __init__(self, win):
        super().__init__(win, "Starting cash")
        d, amt = win.books.starting_cash()
        self.note("How much was in the till and the bank when you started this ledger? Type 0 to remove it.")
        self.e_date = self.row("On this date", line(d or dates.today(), 10, "Date"))
        self.e_amount = self.row(f"Amount ({win.settings.currency})", line(money.plain(amt), 10, "Amount"))
        self.show_form(self.e_amount)

    def save(self):
        self.win.books.set_starting_cash(dates.parse_date(self.e_date.text()),
                                         money.parse_money(self.e_amount.text(), self.win.settings.currency,
                                                           allow_negative=True, allow_zero=True))
        return True


class ContactForm(Form):
    def __init__(self, win, contact: Contact | None = None, kind="customer"):
        self.contact = contact or Contact("", kind)
        super().__init__(win, "Change person" if contact else "Add a person or business")
        c = self.contact
        self.e_name = self.row("Name", line(c.name, name="Name"))
        self.c_kind = self.row("They are a", pick(KIND_LABELS.values(), KIND_LABELS[c.kind], name="Type"))
        self.e_phone = self.row("Phone", line(c.phone, name="Phone"))
        self.e_email = self.row("Email", line(c.email, name="Email"))
        self.t_address = self.row("Address", text_box(c.address))
        self.t_notes = self.row("Notes", text_box(c.notes))
        self.show_form(self.e_name)

    def save(self):
        c = self.contact
        c.name, c.phone, c.email = self.e_name.text(), self.e_phone.text(), self.e_email.text()
        c.kind = {v: k for k, v in KIND_LABELS.items()}[self.c_kind.currentText()]
        c.address, c.notes = plain(self.t_address), plain(self.t_notes)
        return self.win.books.save_contact(c)


class PaymentForm(Form):
    """Record money received for an invoice / a tab, or paid out for a bill."""

    def __init__(self, win, title: str, owed: int, on_save, intro: str = ""):
        self.on_save = on_save
        super().__init__(win, title, "Record payment")
        if intro:
            self.note(intro)
        self.e_date = self.row("Date", line(dates.today(), 10, "Date"))
        self.e_amount = self.row(f"Amount ({win.settings.currency})", line(money.plain(owed), 10, "Amount"),
                                 f"still owed: {win.fmt(owed)}")
        self.e_note = self.row("Note", line(name="Note"))
        self.show_form(self.e_amount)

    def save(self):
        return self.on_save(dates.parse_date(self.e_date.text()),
                            money.parse_money(self.e_amount.text(), self.win.settings.currency), self.e_note.text())


class TabChargeForm(Form):
    """Quick 'put it on the tab': one line, numbered like an invoice so it can still be printed."""

    def __init__(self, win, contact_id: int | None = None):
        super().__init__(win, "Add to a tab", "Add to tab")
        self.cats = _cat_names(win, "in")
        name = win.books.contact(contact_id).name if contact_id else ""
        cat = "Sales" if "Sales" in self.cats else next(iter(self.cats), "")
        self.c_who = self.row("Whose tab", pick(_person_names(win, "customer"), name, editable=True, name="Whose tab"),
                              "type a new name to start a tab")
        self.e_date = self.row("Date", line(dates.today(), 10, "Date"))
        self.e_what = self.row("What for", line(name="What for"))
        self.e_amount = self.row(f"Amount ({win.settings.currency})", line("", 10, "Amount"))
        self.c_cat = self.row("Category", pick(self.cats, cat, name="Category"))
        self.show_form(self.e_what if name else self.c_who)

    def save(self):
        if not self.c_who.currentText().strip():
            raise BooksError("Type whose tab this goes on.")
        if not self.e_what.text().strip():
            raise BooksError("Type what it's for, like “bread and milk”.")
        d = dates.parse_date(self.e_date.text())
        amount = money.parse_money(self.e_amount.text(), self.win.settings.currency)
        cid = self.win.contact_for(self.c_who.currentText(), "customer")
        self.win.books.add_to_tab(cid, d, self.e_what.text(), amount, self.cats[self.c_cat.currentText()])
        self.win.selected_tab = cid
        return cid


class BillForm(Form):
    def __init__(self, win, bill: Bill | None = None):
        self.bill = bill
        super().__init__(win, "Change bill" if bill else "New bill to pay")
        self.cats = _cat_names(win, "out")
        b = bill
        cat = win.books.category_name(b.account_id) if b else "Stock & supplies"
        cat = cat if cat in self.cats else next(iter(self.cats), "")
        self.c_who = self.row("Supplier", pick(_person_names(win, "supplier"), b.contact_name if b else "", editable=True,
                                               name="Supplier"), "type a new name to add them")
        self.e_date = self.row("Bill date", line(b.date if b else dates.today(), 10, "Bill date"))
        self.e_due = self.row("Pay by", line(b.due_date if b else "", 10, "Pay by"), "optional")
        self.e_ref = self.row("Their bill number", line(b.reference if b else "", name="Their bill number"), "optional")
        self.e_what = self.row("What for", line(b.description if b else "", name="What for"))
        self.e_amount = self.row(f"Amount ({win.settings.currency})", line(money.plain(b.amount) if b else "", 10, "Amount"))
        self.c_cat = self.row("Category", pick(self.cats, cat, name="Category"))
        self.show_form(self.c_who)

    def save(self):
        if not self.c_who.currentText().strip():
            raise BooksError("Type who the bill is from.")
        d = dates.parse_date(self.e_date.text())
        due = dates.parse_date(self.e_due.text()) if self.e_due.text().strip() else ""
        amount = money.parse_money(self.e_amount.text(), self.win.settings.currency)
        if self.c_cat.currentText() not in self.cats:
            raise BooksError("Pick a category.")
        cid = self.win.contact_for(self.c_who.currentText(), "supplier")
        b = Bill(cid, d, amount, self.cats[self.c_cat.currentText()], self.e_ref.text(), self.e_what.text(), due,
                 self.bill.id if self.bill else None)
        return self.win.books.save_bill(b)


class InvoiceLine(QWidget):
    """One invoice line: description, quantity, price, category, its amount and a remove button. Wraps."""

    def __init__(self, form: "InvoiceForm", ln: Line | None):
        super().__init__()
        self.form = form
        cur = form.win.settings.currency
        cat = form.cat_names.get(ln.account_id, "") if ln else ("Sales" if "Sales" in form.cats else next(iter(form.cats), ""))
        box, f = flow_box(px(10))
        self.desc = line(ln.description if ln else "", name="Description")
        self.desc.setMinimumWidth(px(220))
        self.desc.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.qty = line(money.fmt_qty(ln.qty) if ln else "1", 4, "Qty")
        self.price = line(money.plain(ln.unit_cents) if ln else "", 8, f"Price ({cur})")
        self.cat = pick(form.cats, cat, name="Category")
        self.total = label("", "title")
        self.total.setWordWrap(False)
        self.remove = icon_only("close", "Remove this line")
        self.remove.setAccessibleName("Remove this line")
        for w in (labelled("Description", self.desc), labelled("Qty", self.qty), labelled(f"Price ({cur})", self.price),
                  labelled("Category", self.cat), self.total, self.remove):
            f.addWidget(w)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, px(4), 0, px(4))
        v.addWidget(box)
        self.qty.textChanged.connect(form.refresh_totals)
        self.price.textChanged.connect(form.refresh_totals)
        self.remove.clicked.connect(lambda: form.remove_line(self))

    def texts(self):
        return self.desc.text().strip(), self.qty.text(), self.price.text(), self.cat.currentText()


class InvoiceForm(Form):
    """Invoice with line items, tax, a payment note ('no card fees') and live totals."""
    wide = True

    def __init__(self, win, inv: Invoice | None = None, contact_id: int | None = None):
        self.inv = inv
        self.lines: list[InvoiceLine] = []
        self.saved_id = None
        self.pdf_path = None
        super().__init__(win, f"Invoice {inv.number}" if inv else "New invoice", "Save",
                         extra_buttons=[("Save & make PDF", self.save_and_pdf)])
        s = win.settings
        self.cats = _cat_names(win, "in")
        self.cat_names = {v: k for k, v in self.cats.items()}
        cname = inv.contact_name if inv else (win.books.contact(contact_id).name if contact_id else "")
        self.c_who = self.row("Customer", pick(_person_names(win, "customer"), cname, editable=True, name="Customer"),
                              "type a new name to add them")
        self.e_number = self.row("Invoice number", line(inv.number if inv else win.books.next_invoice_number(), 8,
                                                         "Invoice number"))
        self.e_date = self.row("Date", line(inv.date if inv else dates.today(), 10, "Date"))
        self.e_due = self.row("Pay by", line(inv.due_date if inv else "", 10, "Pay by"), "optional")
        self.e_tax = self.row("Tax %", line(money.fmt_qty(inv.tax_rate) if inv else s.default_tax, 5, "Tax %"),
                              "0 if you don't charge tax")
        self.body.addSpacing(px(8))
        self.body.addWidget(label("WHAT THEY'RE PAYING FOR", "eyebrow", wrap=True))
        self.lines_box = QVBoxLayout()
        self.lines_box.setSpacing(0)
        self.body.addLayout(self.lines_box)
        self.add_btn = button("Add a line")
        self.add_btn.keep_full_text = True
        self.add_btn.clicked.connect(lambda: self.add_line())
        add_row, af = flow_box()
        af.addWidget(self.add_btn)
        self.body.addWidget(add_row)
        self.totals = label("", "title", wrap=True)
        self.totals.setAlignment(Qt.AlignRight)
        self.body.addWidget(self.totals)
        self.e_note = self.row("Payment note", line(inv.payment_note if inv else s.payment_note, name="Payment note"))
        self.fee_btn = button("Use no-fee note", "flat")
        self.fee_btn.keep_full_text = True
        self.fee_btn.clicked.connect(lambda: self.e_note.setText(SUGGESTED_PAYMENT_NOTE))
        fee_row, ff = flow_box()
        ff.addWidget(self.fee_btn)
        self.body.addWidget(fee_row)
        self.t_notes = self.row("Notes", text_box(inv.notes if inv else "", 2))
        for ln in (inv.lines if inv else [None]):
            self.add_line(ln)
        self.e_tax.textChanged.connect(self.refresh_totals)
        self.refresh_totals()
        self.show_form(self.c_who if not cname else None)

    def add_line(self, ln: Line | None = None) -> InvoiceLine:
        rec = InvoiceLine(self, ln)
        self.lines_box.addWidget(rec)
        self.lines.append(rec)
        self.refresh_totals()
        if self._watching:              # a line added after the form opened is a change, and is watched too
            self.watch(rec)
            for e in rec.findChildren(QLineEdit):
                e.returnPressed.connect(self.ok)
            self.mark_dirty()
        return rec

    def remove_line(self, rec: InvoiceLine):
        if rec in self.lines:
            self.lines.remove(rec)
            self.lines_box.removeWidget(rec)
            rec.hide()
            rec.deleteLater()
        self.refresh_totals()
        self.mark_dirty()

    def collect_lines(self, strict=True) -> list[Line]:
        out = []
        for n, rec in enumerate(self.lines, start=1):
            desc, qty, price, cat = rec.texts()
            if not desc and not price.strip():
                continue                      # an empty spare line is ignored
            try:
                q = money.parse_qty(qty)
                p = money.parse_money(price, self.win.settings.currency, allow_zero=True)
            except money.MoneyError as exc:
                if strict:
                    raise money.MoneyError(f"Line {n}: {exc}") from None
                continue
            if strict and not desc:
                raise BooksError(f"Line {n} needs a description.")
            out.append(Line(desc, q, p, self.cats.get(cat, 0)))
        return out

    def refresh_totals(self, *_):
        if not hasattr(self, "totals"):
            return
        cur = self.win.settings.currency
        for rec in self.lines:
            try:
                rec.total.setText(self.win.fmt(money.line_total(money.parse_qty(rec.qty.text()),
                                                                money.parse_money(rec.price.text(), cur, allow_zero=True))))
            except money.MoneyError:
                rec.total.setText("")
        try:
            rate = money.parse_rate(self.e_tax.text())
        except money.MoneyError:
            rate = Decimal(0)
        inv = Invoice(0, "", self.collect_lines(strict=False), tax_rate=rate)
        tax = f"   Tax {self.win.fmt(inv.tax)}" if inv.tax else ""
        self.totals.setText(f"Subtotal {self.win.fmt(inv.subtotal)}{tax}   Total {self.win.fmt(inv.total)}")

    def save(self):
        if not self.c_who.currentText().strip():
            raise BooksError("Type who the invoice is for.")
        d = dates.parse_date(self.e_date.text())
        due = dates.parse_date(self.e_due.text()) if self.e_due.text().strip() else ""
        rate = money.parse_rate(self.e_tax.text())
        lines = self.collect_lines()
        cid = self.win.contact_for(self.c_who.currentText(), "customer")
        inv = Invoice(cid, d, lines, self.e_number.text(), due, rate, plain(self.t_notes), self.e_note.text(),
                      self.inv.id if self.inv else None)
        iid = self.win.books.save_invoice(inv)
        self.saved_id = iid
        return iid

    def save_and_pdf(self, path: str | None = None):
        if self.ok():
            self.pdf_path = self.win.invoice_to_pdf(self.saved_id, path)


class CategoriesForm(Form):
    edits_ledger = False        # Add / Rename / Remove each save at once

    def __init__(self, win):
        super().__init__(win, "Categories", "Done", cancel=False)
        self.tables: dict[str, RecordTable] = {}
        self.e_name = self.row("Name", line(name="Category name"),
                               "Type a name, then Add or Rename. A category that's been used is hidden instead of "
                               "deleted, so old records keep it.")
        for kind, title in (("in", "Money in"), ("out", "Money out")):
            self.body.addSpacing(px(6))
            self.body.addWidget(label(title.upper(), "eyebrow", wrap=True))
            t = RecordTable([Col("Category", stretch=True)], f"{title} categories", "No categories yet.", min_rows=3)
            self.body.addWidget(t)
            row, f = flow_box(px(8))
            for text, fn in (("Add", self.add), ("Rename", self.rename), ("Remove", self.remove)):
                b = button(text)
                b.keep_full_text = True
                b.setAccessibleName(f"{text} {title.lower()} category")
                b.clicked.connect(lambda _=False, k=kind, fn=fn: fn(k))
                f.addWidget(b)
            self.body.addWidget(row)
            self.tables[kind] = t
        self.fill()
        self.show_form(self.e_name)

    def fill(self):
        for kind, t in self.tables.items():
            t.fill([(r["id"], [r["name"]], None) for r in self.win.books.categories(kind)], t.current_id())

    def save(self):
        return True

    def ok(self) -> bool:            # Enter in the name box adds nothing by surprise; Done just closes
        self.close_form()
        self.win.after_change()
        return True

    def add(self, kind):
        try:
            self.win.books.add_category(self.e_name.text(), kind)
            self.e_name.setText("")
            self.fail("")
        except BooksError as exc:
            self.fail(str(exc))
        self.fill()

    def rename(self, kind):
        cid = self.tables[kind].current_id()
        if not cid:
            return self.fail("Pick a category in the list first.")
        try:
            self.win.books.rename_category(int(cid), self.e_name.text())
            self.fail("")
        except BooksError as exc:
            self.fail(str(exc))
        self.fill()

    def remove(self, kind):
        cid = self.tables[kind].current_id()
        if not cid:
            return self.fail("Pick a category in the list first.")
        how = self.win.books.remove_category(int(cid))
        self.fail("Hidden (it's used in past records)." if how == "hidden" else "")
        self.fill()


class ImportForm(Form):
    """Bring in people or money rows from a CSV: pick the file, match columns, check, import."""
    starts_dirty = True         # the rows aren't in the ledger until you press Import
    wide = True

    def __init__(self, win, what: str, path: str):
        self.what = what
        self.data = importer.read_csv(path)
        super().__init__(win, "Import people" if what == "contacts" else "Import money in & out", "Import")
        self.note(f"{os.path.basename(path)}: {len(self.data.rows):,} rows. Match each item to a column in your file. "
                  "Nothing is added unless every row is fine.")
        heads = [h or f"Column {i + 1}" for i, h in enumerate(self.data.header)]
        self.preview = RecordTable([Col(h) for h in heads], "First rows of the file", "The file has no rows.", min_rows=3)
        self.preview.fill([(n, r, None) for n, r in enumerate(self.data.rows[:8])])
        self.body.addWidget(self.preview)
        fields = importer.CONTACT_FIELDS if what == "contacts" else importer.MONEY_FIELDS
        guess = importer.guess_mapping(self.data.header, fields)
        self.choices = ["(not in my file)"] + heads
        self.combos = {}
        for key in fields:
            cur = self.choices[guess[key] + 1] if guess[key] is not None else self.choices[0]
            self.combos[key] = self.row(importer.FIELD_LABELS[key], pick(self.choices, cur, name=importer.FIELD_LABELS[key]))
        if what == "money":
            self.c_order = self.row("Dates are written", pick(["year-month-day", "month/day/year", "day/month/year"],
                                                              "year-month-day", name="Dates are written"))
        else:
            self.c_kind = self.row("If no type column, they are", pick(KIND_LABELS.values(), KIND_LABELS["customer"],
                                                                       name="Default type"))
        self.report = None
        self.show_form()

    def mapping(self) -> dict:
        return {k: (c.currentIndex() - 1 if c.currentIndex() > 0 else None) for k, c in self.combos.items()}

    def save(self):
        if self.what == "contacts":
            kind = {v: k for k, v in KIND_LABELS.items()}[self.c_kind.currentText()]
            res = importer.import_contacts(self.win.books, self.data, self.mapping(), kind)
        else:
            order = {"year-month-day": "YMD", "month/day/year": "MDY", "day/month/year": "DMY"}[self.c_order.currentText()]
            res = importer.import_money(self.win.books, self.data, self.mapping(), order)
        self.report = res
        if res.problems:
            more = f"\n...and {len(res.problems) - 6} more" if len(res.problems) > 6 else ""
            raise BooksError("Nothing was imported. Please fix these rows and try again:\n" +
                             "\n".join(res.problems[:6]) + more)
        self.win.status(f"Imported {res.added:,} rows" + (f", skipped {res.skipped:,}" if res.skipped else "") + ".")
        return res
