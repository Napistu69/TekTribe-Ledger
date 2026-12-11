"""TekLedger's screens: Welcome (no ledger open), Home, Tabs, Money in & out, Invoices, Bills, People, Reports
and About, plus the status strip along the bottom of the window.

Every row that holds several controls wraps (flow layout), so at big text sizes controls move onto a new line
instead of sliding under each other. Side-by-side columns stack on a narrow window. Lists are RecordTables (see
parts.py): a table while the columns fit, small cards when they don't. The page scrolls downwards as a last resort.
Pages hold no state of their own: refresh() repaints them from the window, because a look change rebuilds them."""
from __future__ import annotations

import os

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QHBoxLayout, QLayout, QSizePolicy, QVBoxLayout, QWidget, QWidgetItem

from .. import APP_FORMER_NAME, APP_VERSION, GITHUB_REPO, dates, reports
from ..db import STATUS_LABELS
from .forms import (KIND_LABELS, BillForm, CategoriesForm, ContactForm, InvoiceForm, MoneyForm, StartingCashForm,
                    TabChargeForm, line, pick)
from .parts import CardGrid, Col, LabeledToggle, RecordTable, StatCard, breakable, flow_box, labelled
from .theme.brand import AppLogo, SplitTitle
from .theme.flowlayout import FlowLayout
from .theme.layout import FlowColumns, SideBySide, pad, px, scroll_page
from .theme.widgets import AppMark, ElidedLabel, GlassPanel, button, ibutton, label

TITLE_ROLES = ("action", "danger")          # "Tek" in the theme's gold button colour, "Ledger" in its ember red
PAGES = (("home", "home", "Home"), ("tabs", "tabs", "Tabs"), ("money", "money", "Money in & out"),
         ("invoices", "invoice", "Invoices"), ("bills", "bill", "Bills"), ("people", "user", "People"),
         ("reports", "report", "Reports"))
PAGE_HINTS = {
    "home": "How the shop is doing at a glance.",
    "tabs": "The corkboard: who has a tab, what's on it, and what they've paid.",
    "money": "Every sale, cost and payment that went through the till.",
    "invoices": "Invoices and tab charges for customers.",
    "bills": "Bills from suppliers that you need to pay.",
    "people": "Customers, regulars and suppliers.",
    "reports": "Pick dates, see the numbers, save them as CSV. Sales on a tab count on the day they're added.",
}
SHOW_CHOICES = ("Everything", "Not paid yet", "Paid")


def title_widget(role: str | None = None) -> SplitTitle:
    t = SplitTitle("Tek", "Ledger", first_role=TITLE_ROLES[0], second_role=TITLE_ROLES[1])
    if role:
        t.setProperty("role", role)
    return t


def bar_button(text: str, icon: str | None = None, variant: str | None = None):
    b = ibutton(text, icon, variant) if icon else button(text, variant)
    b.keep_full_text = True
    return b


def action_row(items) -> QWidget:
    """items: (text, icon or None, variant, callback). Wraps at big text."""
    box, f = flow_box(px(8))
    box.buttons = {}
    for text, icon, variant, cb in items:
        b = bar_button(text, icon, variant)
        b.clicked.connect(lambda _=False, c=cb: c())
        f.addWidget(b)
        box.buttons[text] = b
    return box


class FileBar(QWidget):
    """File ▾ and the quick actions every page has: New Ledger, Open Ledger…, Back Up Now."""

    def __init__(self, win):
        super().__init__()
        self.win = win
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        box, f = flow_box(px(8))
        self.file_btn = bar_button("File ▾", None, "flat")
        self.file_btn.setAccessibleName("File menu")
        self.file_btn.clicked.connect(lambda: win.popup_menu("file", self.file_btn))
        self.new_btn = bar_button("New Ledger", "plus")
        self.open_btn = bar_button("Open Ledger…", "open")
        self.backup_btn = bar_button("Back Up Now", "backup")
        self.new_btn.setToolTip("Make a new ledger file (Ctrl+N)")
        self.open_btn.setToolTip("Open a .tekledger file (Ctrl+O)")
        self.backup_btn.setToolTip("Save a full, dated copy in a Backups folder beside the ledger")
        self.new_btn.clicked.connect(win.new_books_dialog)
        self.open_btn.clicked.connect(win.open_books_dialog)
        self.backup_btn.clicked.connect(lambda: win.backup_now())
        for b in (self.file_btn, self.new_btn, self.open_btn, self.backup_btn):
            f.addWidget(b)
        v.addWidget(box)

    def refresh(self):
        self.backup_btn.setEnabled(self.win.books is not None)


class Page(QWidget):
    key = ""
    title_text = ""

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.root = scroll_page(self, 12)
        self.filebar = FileBar(win)
        self.root.addWidget(self.filebar)
        self.title = label(self.title_text, "h1", wrap=True)
        self.hint = label(PAGE_HINTS.get(self.key, ""), "dim", wrap=True)
        self.root.addWidget(self.title)
        self.root.addWidget(self.hint)
        self.build()

    def build(self):
        pass

    def refresh(self):
        self.filebar.refresh()

    def eyebrow(self, text: str, into=None):
        lb = label(text, "eyebrow", wrap=True)
        (into or self.root).addWidget(lb)
        return lb


class DateFilter(QWidget):
    """Dates: [preset] from … to … [Show]. Choosing a preset fills the dates; typing switches to Custom."""

    def __init__(self, win, prefix: str, on_change):
        super().__init__()
        self.win, self.prefix, self.on_change = win, prefix, on_change
        box, f = flow_box(px(8))
        self.preset = pick(dates.PRESETS, win.filters[prefix + "_preset"], name="Dates")
        self.e_from = line(win.filters[prefix + "_from"], 10, "From")
        self.e_to = line(win.filters[prefix + "_to"], 10, "To")
        self.show_btn = bar_button("Show")
        f.addWidget(labelled("Dates", self.preset))
        f.addWidget(self.e_from)
        f.addWidget(labelled("to", self.e_to))
        f.addWidget(self.show_btn)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(box)
        self.preset.currentTextChanged.connect(self._preset)
        self.e_from.returnPressed.connect(self.typed)
        self.e_to.returnPressed.connect(self.typed)
        self.show_btn.clicked.connect(self.typed)

    def _preset(self, name: str):
        if name != "Custom":
            a, z = ("", "") if name == "Everything" else dates.preset_range(name)
            for e, v in ((self.e_from, a), (self.e_to, z)):
                e.blockSignals(True)
                e.setText(v)
                e.blockSignals(False)
        self.apply()

    def typed(self):
        self.preset.blockSignals(True)
        self.preset.setCurrentText("Custom")
        self.preset.blockSignals(False)
        self.preset.updateGeometry()
        self.apply()

    def apply(self):
        try:
            a = dates.parse_date(self.e_from.text()) if self.e_from.text().strip() else ""
            z = dates.parse_date(self.e_to.text()) if self.e_to.text().strip() else ""
        except dates.DateError as exc:
            return self.win.status(str(exc))
        f = self.win.filters
        f[self.prefix + "_preset"] = self.preset.currentText()
        f[self.prefix + "_from"], f[self.prefix + "_to"] = a, z
        self.on_change()


# ---- welcome ------------------------------------------------------------------------------------------------
class WelcomePage(Page):
    key, title_text = "welcome", "Welcome"

    def build(self):
        self.hint.setText("A free ledger for your shop. Everything stays on this PC.")
        card = GlassPanel("panel", 18)
        v = QVBoxLayout(card)
        v.setContentsMargins(pad(20), pad(18), pad(20), pad(18))
        v.setSpacing(px(10))
        v.addWidget(label("Your ledger lives in one file on this PC. You own it: copy it, back it up, open it anywhere. "
                          "Every entry is saved the moment you confirm it. No account, no subscription, nothing "
                          "locked.", "dim", wrap=True))
        self.actions = action_row([("New Ledger", "plus", "primary", self.win.new_books_dialog),
                                   ("Open Ledger…", "open", None, self.win.open_books_dialog)])
        v.addWidget(self.actions)
        self.root.addWidget(card)
        self.recent_title = self.eyebrow("RECENT LEDGERS")
        self.recent_box = QVBoxLayout()
        self.recent_box.setSpacing(px(4))
        self.root.addLayout(self.recent_box)
        self.root.addStretch(1)

    def refresh(self):
        super().refresh()
        while self.recent_box.count():
            w = self.recent_box.takeAt(0).widget()
            if w is not None:
                w.hide()
                w.deleteLater()
        recent = self.win.settings.recent_ledgers
        self.recent_title.setVisible(bool(recent))
        self.recent_buttons = []
        for p in recent:
            row = QWidget()
            h = QVBoxLayout(row)
            h.setContentsMargins(0, 0, 0, px(4))
            h.setSpacing(0)
            b = bar_button(os.path.splitext(os.path.basename(p))[0], "open", "flat")
            b.setToolTip(p)
            b.clicked.connect(lambda _=False, p=p: self.win.open_books(p))
            box, f = flow_box()
            f.addWidget(b)
            h.addWidget(box)
            h.addWidget(label(breakable(p), "caption", wrap=True))
            self.recent_box.addWidget(row)
            self.recent_buttons.append(b)


# ---- home ---------------------------------------------------------------------------------------------------
class HomePage(Page):
    key, title_text = "home", "Home"

    def build(self):
        w = self.win
        self.actions = action_row([("Money in", "plus", "primary", lambda: MoneyForm(w, "in")),
                                   ("Money out", "plus", None, lambda: MoneyForm(w, "out")),
                                   ("Add to a tab", "plus", None, lambda: TabChargeForm(w)),
                                   ("New invoice", "plus", None, lambda: InvoiceForm(w))])
        self.root.addWidget(self.actions)
        self.cards_holder = QVBoxLayout()
        self.root.addLayout(self.cards_holder)
        cols = FlowColumns(2, 18, 440)
        self.eyebrow("BIGGEST TABS", cols.columns[0])
        self.top_tabs = RecordTable([Col("Name", stretch=True), Col("Owes you", "right")], "Biggest tabs",
                                    "Nobody owes you anything right now.")
        self.top_tabs.activated.connect(lambda cid: w.open_tab(cid))
        cols.columns[0].addWidget(self.top_tabs, 1)
        self.eyebrow("LATEST MONEY IN & OUT", cols.columns[1])
        self.latest = RecordTable([Col("Date"), Col("What", stretch=True), Col("Amount", "right")], "Latest money",
                                  "No money in or out yet.")
        cols.columns[1].addWidget(self.latest, 1)
        self.root.addWidget(cols, 1)

    def refresh(self):
        super().refresh()
        w, b = self.win, self.win.books
        start, end = dates.month_range()
        inc = reports.money_in(b, start, end).totals["Total money in"]
        exp = reports.money_out(b, start, end).totals["Total money out"]
        tabs = b.tabs()
        owed = sum(t.owed_to_you for t in tabs)
        you_owe = sum(t.you_owe for t in tabs)
        till = b.account_balance("till")
        month = dates.today()[:7]
        while self.cards_holder.count():
            old = self.cards_holder.takeAt(0).widget()
            if old is not None:
                old.hide()
                old.deleteLater()
        grid = CardGrid(3)
        self.cards = grid
        for t, v, s, tone in [("Money in this month", w.fmt(inc), f"{month} · sales, incl. on tabs", "good"),
                              ("Money out this month", w.fmt(exp), f"{month} · costs and bills", None),
                              ("Net this month", w.fmt(inc - exp), "in minus out", "good" if inc >= exp else "warn"),
                              ("Owed to you", w.fmt(owed), f"{sum(1 for t in tabs if t.owed_to_you)} open tabs", "gold"),
                              ("You owe", w.fmt(you_owe), "unpaid bills", "warn" if you_owe else None),
                              ("In the till & bank", w.fmt(till),
                               "now" if b.starting_cash()[1] else "set Starting cash on Money in & out", None)]:
            grid.add(StatCard(t, v, s, tone))
        self.cards_holder.addWidget(grid)
        top = sorted([t for t in tabs if t.owed_to_you], key=lambda t: -t.owed_to_you)[:10]
        self.top_tabs.fill([(t.contact_id, [t.name, w.fmt(t.owed_to_you)], None) for t in top])
        self.latest.fill([(r.tx_id, [r.date, r.what + (f" · {r.contact_name}" if r.contact_name else ""),
                                     ("+" if r.amount > 0 else "") + w.fmt(r.amount)], "good" if r.amount > 0 else None)
                          for r in b.money_rows()[:12]])


# ---- tabs -----------------------------------------------------------------------------------------------------
class TabsPage(Page):
    key, title_text = "tabs", "Tabs"

    def build(self):
        w = self.win
        self.actions = action_row([("Add to a tab", "plus", "primary", lambda: TabChargeForm(w, w.selected_tab)),
                                   ("Take payment", None, None, w.pay_selected_tab),
                                   ("New invoice", None, None, lambda: InvoiceForm(w, contact_id=w.selected_tab)),
                                   ("Save as CSV…", None, None, lambda: w.save_tab_csv())])
        self.root.addWidget(self.actions)
        cols = FlowColumns(2, 18, 400)
        left, right = cols.columns
        find, f = flow_box(px(10))
        self.search = line(w.filters["tabs_search"], 10, "Find a tab")
        self.search.setPlaceholderText("Name…")
        self.open_only = LabeledToggle("Open tabs only", w.filters["tabs_open_only"])
        f.addWidget(labelled("Find", self.search))
        f.addWidget(self.open_only)
        left.addWidget(find)
        self.list = RecordTable([Col("Name", stretch=True), Col("On the tab", "right")], "Tabs", "")
        left.addWidget(self.list, 1)
        self.search.textChanged.connect(self._filter)
        self.open_only.toggled.connect(self._filter)
        self.list.picked.connect(self._picked)
        self.detail = GlassPanel("card", 14)
        dv = QVBoxLayout(self.detail)
        dv.setContentsMargins(pad(16), pad(12), pad(16), pad(12))
        dv.setSpacing(px(2))
        self.d_name = label("", "h2", wrap=True)
        self.d_contact = label("", "caption", wrap=True)
        self.d_eyebrow = label("ON THE TAB", "eyebrow", wrap=True)
        self.d_balance = label("", "h2", wrap=True)
        for x in (self.d_name, self.d_contact, self.d_eyebrow, self.d_balance):
            dv.addWidget(x)
        right.addWidget(self.detail)
        self.rows_title = self.eyebrow("WHAT'S ON THE TAB (OLDEST FIRST)", right)
        self.rows = RecordTable([Col("Date"), Col("What", stretch=True), Col("Added", "right"), Col("Paid", "right"),
                                 Col("Tab total", "right")], "What's on the tab", "Nothing on this tab.")
        self.rows.activated.connect(self._open_row)
        right.addWidget(self.rows, 1)
        self.you_owe = label("", "caption", wrap=True)
        right.addWidget(self.you_owe)
        self.none = label("", "dim", wrap=True)
        right.addWidget(self.none)
        self.root.addWidget(cols, 1)
        self._tab_rows = []

    def _filter(self, *_):
        w = self.win
        w.filters["tabs_search"] = self.search.text()
        w.filters["tabs_open_only"] = self.open_only.isChecked()
        self.refresh()

    def _picked(self, cid):
        if cid is not None:
            self.win.selected_tab = int(cid)
        self._show_detail()

    def refresh(self):
        super().refresh()
        w = self.win
        q = w.filters["tabs_search"].strip().lower()
        only = w.filters["tabs_open_only"]
        rows = [r for r in w.books.tabs(include_settled=True)
                if (r.owed_to_you if only else (r.kind in ("customer", "both") or r.owed_to_you)) and q in r.name.lower()]
        self.list.fill([(r.contact_id, [r.name, w.fmt(r.owed_to_you)], "warn" if r.owed_to_you else None) for r in rows])
        if w.selected_tab in self.list.ids():
            self.list.select(w.selected_tab, emit=False)
        elif rows:
            w.selected_tab = rows[0].contact_id
            self.list.select(w.selected_tab, emit=False)
        else:
            w.selected_tab = None if only or q else w.selected_tab
        self._show_detail()

    def _show_detail(self):
        w = self.win
        cid = self.list.current_id()
        has = cid is not None
        for x in (self.detail, self.rows_title, self.rows, self.you_owe):
            x.setVisible(has)
        self.none.setVisible(not has)
        if not has:
            self.none.setText("No open tabs. Switch off “Open tabs only” to see everyone, or use “Add to a tab”."
                              if w.books.contacts("customer") else
                              "No tabs yet. Use “Add to a tab” to put something on someone's tab.")
            self._tab_rows = []
            return
        c = w.books.contact(int(cid))
        bal = w.books.account_balance("owed_to_you", contact_id=c.id)
        self.d_name.setText(c.name)
        self.d_contact.setText(" · ".join(x for x in (c.phone, c.email) if x) or KIND_LABELS[c.kind])
        self.d_balance.setText(w.fmt(bal))
        from .parts import tone_colour
        self.d_balance.setStyleSheet(f"color: {tone_colour('gold' if bal else 'good').name()};")
        self._tab_rows = w.books.tab(c.id)
        self.rows.fill([(n, [r.date, r.what, w.fmt(r.charge) if r.charge else "", w.fmt(r.payment) if r.payment else "",
                             w.fmt(r.balance)], "good" if r.payment else None) for n, r in enumerate(self._tab_rows)])
        sup = w.books.tab(c.id, "you_owe")
        self.you_owe.setText(f"YOU OWE {c.name.upper()}: {w.fmt(sup[-1].balance)} (see Bills)" if sup else "")
        self.you_owe.setVisible(bool(sup))

    def _open_row(self, n):
        if n is None or not (0 <= int(n) < len(self._tab_rows)):
            return
        r = self._tab_rows[int(n)]
        if r.invoice_id:
            InvoiceForm(self.win, self.win.books.invoice(r.invoice_id))


# ---- money in & out ----------------------------------------------------------------------------------------
class MoneyPage(Page):
    key, title_text = "money", "Money in & out"

    def build(self):
        w = self.win
        self.actions = action_row([("Money in", "plus", "primary", lambda: MoneyForm(w, "in")),
                                   ("Money out", "plus", None, lambda: MoneyForm(w, "out")),
                                   ("Change", None, None, w.edit_money), ("Delete", None, None, w.delete_money),
                                   ("Import CSV…", None, "flat", lambda: w.import_dialog("money")),
                                   ("Categories…", None, "flat", lambda: CategoriesForm(w)),
                                   ("Starting cash…", None, "flat", lambda: StartingCashForm(w))])
        self.root.addWidget(self.actions)
        flt, f = flow_box(px(14))
        self.dates = DateFilter(w, "money", self.refresh)
        self.kind = pick(["Everything", "Money in", "Money out"], w.filters["money_kind"], name="Show")
        self.kind.currentTextChanged.connect(lambda t: (w.filters.__setitem__("money_kind", t), self.refresh()))
        f.addWidget(self.dates)
        f.addWidget(labelled("Show", self.kind))
        self.root.addWidget(flt)
        self.table = RecordTable([Col("Date"), Col("In / out", "center"), Col("Amount", "right"), Col("What"),
                                  Col("Who"), Col("Note", stretch=True)], "Money in and out",
                                 "Nothing in these dates. Use “Money in” or “Money out” to add an entry.")
        self.table.picked.connect(lambda i: w.sel.__setitem__("money", i))
        self.table.activated.connect(lambda _i: w.edit_money())
        self.root.addWidget(self.table, 1)
        self.totals = label("", "title", wrap=True)
        self.root.addWidget(self.totals)

    def refresh(self):
        super().refresh()
        w = self.win
        kind = {"Money in": "in", "Money out": "out"}.get(w.filters["money_kind"])
        rows = w.books.money_rows(*w.date_range("money"), kind=kind)
        w.money_rows = {r.tx_id: r for r in rows}
        self.table.fill([(r.tx_id, [r.date, "In" if r.amount > 0 else "Out", w.fmt(abs(r.amount)), r.what,
                                    r.contact_name, r.note], "good" if r.amount > 0 else None) for r in rows],
                        w.sel.get("money"))
        i = sum(r.amount for r in rows if r.amount > 0)
        o = -sum(r.amount for r in rows if r.amount < 0)
        self.totals.setText(f"{len(rows)} entries · Into the till {w.fmt(i)} · Out of the till {w.fmt(o)} · "
                            f"Difference {w.fmt(i - o)}")


# ---- invoices ---------------------------------------------------------------------------------------------------
class InvoicesPage(Page):
    key, title_text = "invoices", "Invoices"

    def build(self):
        w = self.win
        self.actions = action_row([("New invoice", "plus", "primary", lambda: InvoiceForm(w)),
                                   ("Open", None, None, w.open_invoice),
                                   ("Take payment", None, None, w.pay_invoice),
                                   ("Mark paid", None, None, w.mark_invoice_paid),
                                   ("Mark not paid", None, None, w.mark_invoice_unpaid),
                                   ("Save PDF…", None, None, lambda: w.invoice_to_pdf(w.sel.get("invoices"))),
                                   ("Delete", None, None, w.delete_invoice)])
        self.root.addWidget(self.actions)
        self.show_ = pick(SHOW_CHOICES, w.filters["inv_show"], name="Show")
        self.show_.currentTextChanged.connect(lambda t: (w.filters.__setitem__("inv_show", t), self.refresh()))
        flt, f = flow_box()
        f.addWidget(labelled("Show", self.show_))
        self.root.addWidget(flt)
        self.table = RecordTable([Col("Number"), Col("Date"), Col("Customer", stretch=True), Col("Total", "right"),
                                  Col("Paid", "right"), Col("Still owed", "right"), Col("Status", "center")], "Invoices",
                                 "No invoices here yet. Use “New invoice” to make one.")
        self.table.picked.connect(lambda i: w.sel.__setitem__("invoices", i))
        self.table.activated.connect(lambda _i: w.open_invoice())
        self.root.addWidget(self.table, 1)
        self.totals = label("", "title", wrap=True)
        self.root.addWidget(self.totals)

    def refresh(self):
        super().refresh()
        w = self.win
        show = w.filters["inv_show"]
        invs = [i for i in w.books.invoices() if show == "Everything" or (show == "Paid") == (i.balance <= 0)]
        self.table.fill([(i.id, [i.number, i.date, i.contact_name, w.fmt(i.total), w.fmt(i.paid), w.fmt(i.balance),
                                 STATUS_LABELS[i.status]], {"paid": "good", "overdue": "warn"}.get(i.status))
                         for i in invs], w.sel.get("invoices"))
        if w.sel.get("invoices") not in self.table.ids():
            w.sel["invoices"] = None
        self.totals.setText(f"{len(invs)} invoices · still owed {w.fmt(sum(i.balance for i in invs))}")


# ---- bills ------------------------------------------------------------------------------------------------------
class BillsPage(Page):
    key, title_text = "bills", "Bills"

    def build(self):
        w = self.win
        self.actions = action_row([("New bill", "plus", "primary", lambda: BillForm(w)),
                                   ("Change", None, None, w.edit_bill),
                                   ("Record payment", None, None, w.pay_bill),
                                   ("Mark paid", None, None, w.mark_bill_paid),
                                   ("Mark not paid", None, None, w.mark_bill_unpaid),
                                   ("Delete", None, None, w.delete_bill)])
        self.root.addWidget(self.actions)
        self.show_ = pick(SHOW_CHOICES, w.filters["bill_show"], name="Show")
        self.show_.currentTextChanged.connect(lambda t: (w.filters.__setitem__("bill_show", t), self.refresh()))
        flt, f = flow_box()
        f.addWidget(labelled("Show", self.show_))
        self.root.addWidget(flt)
        self.table = RecordTable([Col("Date"), Col("Supplier", stretch=True), Col("Bill no."), Col("What for"),
                                  Col("Amount", "right"), Col("Still owed", "right"), Col("Pay by"),
                                  Col("Status", "center")], "Bills", "No bills here. Use “New bill” to add one.")
        self.table.picked.connect(lambda i: w.sel.__setitem__("bills", i))
        self.table.activated.connect(lambda _i: w.edit_bill())
        self.root.addWidget(self.table, 1)
        self.totals = label("", "title", wrap=True)
        self.root.addWidget(self.totals)

    def refresh(self):
        super().refresh()
        w = self.win
        show = w.filters["bill_show"]
        bills = [b for b in w.books.bills() if show == "Everything" or (show == "Paid") == (b.balance <= 0)]
        self.table.fill([(b.id, [b.date, b.contact_name, b.reference, b.description, w.fmt(b.amount), w.fmt(b.balance),
                                 b.due_date, STATUS_LABELS[b.status]], {"paid": "good", "overdue": "warn"}.get(b.status))
                         for b in bills], w.sel.get("bills"))
        if w.sel.get("bills") not in self.table.ids():
            w.sel["bills"] = None
        self.totals.setText(f"{len(bills)} bills · you still owe {w.fmt(sum(b.balance for b in bills))}")


# ---- people -----------------------------------------------------------------------------------------------------
class PeoplePage(Page):
    key, title_text = "people", "People"

    def build(self):
        w = self.win
        self.actions = action_row([("Add a person", "plus", "primary", lambda: ContactForm(w)),
                                   ("Change", None, None, w.edit_person), ("Delete", None, None, w.delete_person),
                                   ("Open their tab", None, None, lambda: w.open_tab(w.sel.get("people"))),
                                   ("Import CSV…", None, "flat", lambda: w.import_dialog("contacts"))])
        self.root.addWidget(self.actions)
        self.table = RecordTable([Col("Name", stretch=True), Col("Type"), Col("Phone"), Col("Email"),
                                  Col("Owes you", "right"), Col("You owe", "right")], "People",
                                 "Nobody yet. Use “Add a person”, or import a CSV.")
        self.table.picked.connect(lambda i: w.sel.__setitem__("people", i))
        self.table.activated.connect(lambda _i: w.edit_person())
        self.root.addWidget(self.table, 1)
        self.totals = label("", "title", wrap=True)
        self.root.addWidget(self.totals)

    def refresh(self):
        super().refresh()
        w = self.win
        bal = {t.contact_id: t for t in w.books.tabs(include_settled=True)}
        people = w.books.contacts()

        def amount(cid, attr):
            t = bal.get(cid)
            return w.fmt(getattr(t, attr)) if t and getattr(t, attr) else ""
        self.table.fill([(c.id, [c.name, KIND_LABELS[c.kind], c.phone, c.email, amount(c.id, "owed_to_you"),
                                 amount(c.id, "you_owe")], None) for c in people], w.sel.get("people"))
        if w.sel.get("people") not in self.table.ids():
            w.sel["people"] = None
        self.totals.setText(f"{len(people)} people and businesses")


# ---- reports ----------------------------------------------------------------------------------------------------
class ReportsPage(Page):
    key, title_text = "reports", "Reports"

    def build(self):
        w = self.win
        flt, f = flow_box(px(14))
        self.which = pick(list(reports.REPORTS), w.filters["report"], name="Report")
        self.which.currentTextChanged.connect(lambda t: (w.filters.__setitem__("report", t), self.refresh()))
        self.dates = DateFilter(w, "report", self.refresh)
        self.save_btn = bar_button("Save as CSV…", None, "primary")
        self.save_btn.clicked.connect(lambda: w.save_report_csv())
        f.addWidget(labelled("Report", self.which))
        f.addWidget(self.dates)
        f.addWidget(self.save_btn)
        self.root.addWidget(flt)
        self.table_holder = QVBoxLayout()
        self.root.addLayout(self.table_holder, 1)
        self.totals_holder = QVBoxLayout()
        self.root.addLayout(self.totals_holder)
        self.note = label("", "caption", wrap=True)
        self.root.addWidget(self.note)
        self.table = None

    def refresh(self):
        super().refresh()
        w = self.win
        rep = reports.run(w.books, w.filters["report"], *w.date_range("report"))
        w.report = rep
        for holder in (self.table_holder, self.totals_holder):
            while holder.count():
                old = holder.takeAt(0).widget()
                if old is not None:
                    old.hide()
                    old.deleteLater()
        cols = [Col(c or "Item", "right" if i in rep.money_cols else "left", stretch=i == 0)
                for i, c in enumerate(rep.columns)]
        self.table = RecordTable(cols, rep.title, "Nothing in these dates.")
        self.table.fill([(n, [w.fmt(c) if i in rep.money_cols else c for i, c in enumerate(r)], None)
                         for n, r in enumerate(rep.rows)])
        self.table_holder.addWidget(self.table)
        when = f"on {rep.end}" if rep.title == "Who owes what" else f"{rep.start} to {rep.end}"
        when = when.replace("0001-01-01", "the start").replace("9999-12-31", "today")
        grid = CardGrid(3)
        for k, val in rep.totals.items():
            grid.add(StatCard(k, w.fmt(val), when, "gold"))
        self.totals_holder.addWidget(grid)
        self.note.setText(rep.note.replace("9999-12-31", "today") if rep.note else "")
        self.note.setVisible(bool(rep.note))


# ---- about ------------------------------------------------------------------------------------------------------
class AboutPage(QWidget):
    BUILT_ON = [("Qt for Python (PySide6)", "LGPL", "The windows and controls you see"),
                ("ReportLab", "BSD", "Makes the invoice PDFs"),
                ("Pillow", "MIT-CMU", "Reads your logo for invoices"),
                ("DejaVu fonts", "Free licence", "The letters on invoices"),
                ("SQLite (through Python)", "Public domain", "Keeps your ledger file"),
                ("Python", "PSF", "The language TekLedger is written in")]

    def __init__(self, win, parent=None):
        super().__init__(parent)
        self.win = win
        root = scroll_page(self, 8)
        wrap = QHBoxLayout()
        wrap.addStretch(1)
        card = GlassPanel("panel", 20)
        card.setMaximumWidth(px(780))
        card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        wrap.addWidget(card, 100)
        wrap.addStretch(1)
        root.addLayout(wrap)
        root.addStretch(1)
        v = QVBoxLayout(card)
        side = min(pad(24), 28)
        v.setContentsMargins(side, pad(28), side, pad(26))
        v.setSpacing(px(8))
        logo = AppLogo(win.logo_path, 68)
        col_holder = QWidget()
        col = QVBoxLayout(col_holder)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(3)
        row = FlowLayout(spacing=10)
        self.title = title_widget("h1")
        row.addWidget(self.title)
        row.addWidget(label(f"v{APP_VERSION}", chip="accent"))
        col.addLayout(row)
        col.addWidget(label("Free bookkeeping, invoices and community tabs for small shops. Built for the Tribe; asks "
                            "nothing in return. No account, no cloud, no tracking, no paywall. Your ledger is one "
                            "file on this PC, and Export Everything gives you all of it as plain CSV at any time. "
                            "MIT licence.", "dim", wrap=True))
        col.addWidget(label(f"Formerly {APP_FORMER_NAME}. The GitHub project keeps its old name ({GITHUB_REPO}) so "
                            "old links keep working. Your .tekledger files open just as before.", "faint", wrap=True))
        v.addWidget(SideBySide(logo if logo.has_image() else AppMark(68, "grid"), col_holder, min_main=300, spacing=20))
        v.addSpacing(px(10))
        v.addWidget(label("THIS COMPUTER", "eyebrow", wrap=True))
        self.info = {}
        for key, name in (("ledger", "Ledger file"), ("settings", "Settings folder"), ("display", "Display")):
            v.addWidget(label(name, "title"))
            lb = label("", "caption", wrap=True)
            lb.setTextInteractionFlags(Qt.TextSelectableByMouse)
            self.info[key] = lb
            v.addWidget(lb)
        v.addSpacing(px(10))
        v.addWidget(label("BUILT ON", "eyebrow", wrap=True))
        for name, lic, why in self.BUILT_ON:
            r = FlowLayout(spacing=px(14))
            r.setContentsMargins(0, px(7), 0, px(7))
            r.addWidget(label(name, "title"))
            r.addWidget(label(why, "caption"))
            r.addWidget(label(lic, chip="accent"))
            holder = QWidget()
            holder.setLayout(r)
            v.addWidget(holder)
        v.addSpacing(px(6))
        v.addWidget(label("TekLedger only goes online when you ask it to check for updates (one question to GitHub; "
                          "nothing about you or your ledger is sent). The start-up check is off unless you switch it "
                          "on in Settings.", "faint", wrap=True))
        v.addSpacing(px(12))
        row = FlowLayout(spacing=10)
        self.gh = ibutton("GitHub", "link", "primary")
        self.ov = ibutton("overseer.ae", "link")
        self.up = ibutton("Check for updates", "retry")
        self.copy = ibutton("Copy details", "paste")
        for b in (self.gh, self.ov, self.up, self.copy):
            b.keep_full_text = True
            row.addWidget(b)
        self.gh.clicked.connect(lambda: win.open_link(win.URL_GITHUB))
        self.ov.clicked.connect(lambda: win.open_link(win.URL_OVERSEER))
        self.up.clicked.connect(lambda: win.check_updates(manual=True))
        self.copy.clicked.connect(win.copy_about_details)
        v.addLayout(row)
        self.update_status = label(win.update_status, "faint", wrap=True)
        v.addWidget(self.update_status)
        self.refresh()

    def refresh(self):
        w = self.win
        self.info["ledger"].setText(breakable(w.books.path if w.books else "none open"))
        self.info["settings"].setText(breakable(w.settings_folder()))
        self.info["display"].setText(w.display_summary())


# ---- status strip -----------------------------------------------------------------------------------------------
class _StripLayout(QLayout):
    """Lays out the status strip: [ledger name | status | saved mark] on one line when there is room, otherwise
    one under the other. The name gets at most a quarter of the line (it may end in "…"); the saved mark always
    shows whole; the status takes the rest and wraps. Height follows the width, so nothing ever overlaps."""

    STACK_BELOW = 820

    def __init__(self, parent, ledger, status, save):
        super().__init__(parent)
        self.parts = (ledger, status, save)
        self._items = []
        for w in self.parts:
            self.addChildWidget(w)           # makes the widget a child of the strip (without this it is a loose window)
            self._items.append(QWidgetItem(w))

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._place(QRect(0, 0, width, 0), False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        m = self.contentsMargins()
        return QSize(px(120) + m.left() + m.right(), self.heightForWidth(px(400)))

    def expandingDirections(self):
        return Qt.Orientations(Qt.Orientation(0))

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._place(rect, True)

    def stacked(self, width: int) -> bool:
        return width < px(self.STACK_BELOW)

    def _place(self, rect, apply: bool) -> int:
        ledger, status, save = self.parts
        m = self.contentsMargins()
        area = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        gap = self.spacing()
        shown = [w for w in self.parts if not w.isHidden()]
        if not shown:
            return m.top() + m.bottom()
        if self.stacked(rect.width()):
            y = area.y()
            for w in shown:
                h = w.heightForWidth(area.width()) if w.hasHeightForWidth() else w.sizeHint().height()
                h = max(h, w.sizeHint().height() if not w.hasHeightForWidth() else h)
                if apply:
                    w.setGeometry(QRect(area.x(), y, area.width(), h))
                y += h + gap
            return y - gap - rect.y() + m.bottom()
        x, right = area.x(), area.right() + 1
        heights = []
        if not ledger.isHidden():
            lw = max(px(60), min(ledger.sizeHint().width(), area.width() // 4))
            heights.append((ledger, QRect(x, area.y(), lw, ledger.sizeHint().height())))
            x += lw + gap
        if not save.isHidden():
            sw = min(QFontMetrics(save.font()).horizontalAdvance(save.text()) + 4, area.width() * 2 // 5)
            heights.append((save, QRect(right - sw, area.y(), sw, save.heightForWidth(sw))))
            right -= sw + gap
        if not status.isHidden():
            stw = max(px(40), right - x)
            heights.append((status, QRect(x, area.y(), stw, status.heightForWidth(stw))))
        tall = max(r.height() for _, r in heights)
        if apply:
            for w, r in heights:
                w.setGeometry(QRect(r.x(), area.y() + (tall - r.height()) // 2, r.width(), r.height()))
        return tall + m.top() + m.bottom()


class StatusStrip(QWidget):
    """Bottom of the window: which ledger is open, the last thing that happened, and the Saved indicator.
    The ledger's file name is the one place allowed to end in "…" (its full path is in the tooltip)."""

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.ledger = ElidedLabel("")
        self.ledger.setProperty("role", "caption")
        self.ledger.setAccessibleName("Open ledger")
        self.status = label("", "caption", wrap=True)
        self.status.setAccessibleName("Status")
        self.save = label("", "caption", wrap=True)
        self.save.setAccessibleName("Saved indicator")
        self.box = _StripLayout(self, self.ledger, self.status, self.save)
        m = min(pad(24), 40)
        self.box.setContentsMargins(m, px(6), m, px(8))
        self.box.setSpacing(px(14))
        sp = self.sizePolicy()
        sp.setHeightForWidth(True)
        self.setSizePolicy(sp)

    @property
    def _stacked(self) -> bool:
        return self.box.stacked(self.width())

    def set_status(self, text: str):
        """Shown so long paths can wrap at each folder (the plain text stays in win.status_msg)."""
        self.status.setText(breakable(text))
        self.box.invalidate()

    def set_save(self, text: str):
        self.save.setText(text)
        self.save.setAlignment((Qt.AlignLeft if self._stacked else Qt.AlignRight) | Qt.AlignVCenter)
        self.box.invalidate()
