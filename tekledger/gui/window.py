"""TekLedger's main window: the glass shell with the ledger pages, Settings and About, and every action.

All app state (the open ledger, filters, selections, the Saved indicator, settings) lives here, never only in
widgets, because a look change rebuilds every widget (see the glass kit's GlassShell). refresh() repaints the
screens from this state."""
from __future__ import annotations

import datetime as dt
import os
import sqlite3
import sys
import threading

from PySide6.QtCore import QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QFileDialog, QMenu

from .. import (APP_NAME, APP_VERSION, LEDGER_EXT, URL_GITHUB, URL_OVERSEER, config, dates, is_ledger_path, money,
                reports, updates)
from ..db import Books, BooksError, Contact
from ..pdf import invoice_pdf
from ..savestate import PENDING, SAVED, SAVING, SaveState
from ..settings import Settings
from . import settings_pages
from .forms import NO_ONE, BillForm, ContactForm, ImportForm, InvoiceForm, MoneyForm, PaymentForm, StartingCashForm
from .pages import (PAGES, TITLE_ROLES, AboutPage, BillsPage, HomePage, InvoicesPage, MoneyPage, PeoplePage,
                    ReportsPage, StatusStrip, TabsPage, WelcomePage)
from .parts import tone_colour
from .theme.manager import manager
from .theme.settings_kit import PreviewText
from .theme.shell import SETTINGS, GlassShell, NavItem

OPEN_FILTER = f"TekLedger files (*{LEDGER_EXT})"
SAVED_FLASH_MS = 1500
PAGE_CLASSES = {"home": HomePage, "tabs": TabsPage, "money": MoneyPage, "invoices": InvoicesPage, "bills": BillsPage,
                "people": PeoplePage, "reports": ReportsPage}
WELCOME = "welcome"


def asset_path(*parts: str) -> str:
    base = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(base, "assets", *parts)


class TekLedgerWindow(GlassShell):
    URL_GITHUB = URL_GITHUB
    URL_OVERSEER = URL_OVERSEER
    _update_done = Signal(object, bool)

    def __init__(self, settings: Settings | None = None, books_path: str | None = None, interactive: bool = True,
                 startup_checks: bool = True, autoload: bool = True):
        icon = asset_path("icon.png")
        super().__init__(APP_NAME, APP_VERSION, glyph="grid", start_page="home", defer_build=True,
                         logo_path=icon if os.path.isfile(icon) else None, split_prefix="Tek")
        self.settings = settings or Settings.load()
        self.interactive = interactive          # False in tests: no message boxes or file pickers pop up by surprise
        self.books: Books | None = None
        self.forms: list = []
        self.last_form = None
        self.selected_tab: int | None = None
        self.sel: dict = {"money": None, "invoices": None, "bills": None, "people": None}
        self.money_rows: dict = {}
        self.report = None
        self.save_state = SaveState()
        self.status_msg = "Ready"
        self.update_status = ""
        self.update_result: updates.UpdateResult | None = None
        self._busy = 0
        self._closing_ok = False
        self._menu = None
        self.filters = {"money_preset": "This month", "money_kind": "Everything", "inv_show": "Everything",
                        "bill_show": "Everything", "report": "Money in", "report_preset": "This month",
                        "tabs_open_only": True, "tabs_search": ""}
        self.filters["money_from"], self.filters["money_to"] = dates.month_range()
        self.filters["report_from"], self.filters["report_to"] = dates.month_range()
        self._settle_timer = QTimer(self, singleShot=True, interval=SAVED_FLASH_MS, timeout=self._settle)
        self._update_done.connect(self._on_update_result)
        self.shortcuts = {}
        for keys, slot in (("Ctrl+N", self.new_books_dialog), ("Ctrl+O", self.open_books_dialog),
                           ("Ctrl+S", self.save_shortcut), ("Ctrl+Shift+S", self.backup_dialog),
                           ("F1", lambda: self.navigate("about"))):
            self.shortcuts[keys] = QShortcut(QKeySequence(keys), self, activated=lambda s=slot: self._key(s))
        self.build()
        self._size_to_screen()
        if autoload:
            path = books_path or (self.settings.default_ledger if self.settings.open_default_on_start
                                  and os.path.isfile(self.settings.default_ledger) else None)
            if path:
                self.open_books(path)
        if startup_checks and self.settings.check_updates_on_start:
            QTimer.singleShot(1500, lambda: self.check_updates(manual=False))

    # ---- glass shell hooks --------------------------------------------------------------------
    def nav_items(self):
        items = [NavItem(key, icon, text, lambda k=key: PAGE_CLASSES[k](self)) for key, icon, text in PAGES]
        return items + [NavItem(SETTINGS, "settings", "Settings", None, bottom=True),
                        NavItem("about", "info", "About", lambda: AboutPage(self), bottom=True)]

    def settings_sections(self):
        return settings_pages.sections(self)

    def preview_text(self):
        return PreviewText(title="Old Tom's tab", subtitle="Bread, milk and eggs · $7.85", chip="Saved ✓",
                           button="Money in")

    def on_built(self):
        tb = getattr(self, "titlebar", None)
        if tb is not None and hasattr(tb.title, "first_role"):
            tb.title.first_role, tb.title.second_role = TITLE_ROLES
            tb.title._refresh()
        welcome = WelcomePage(self)
        self.pages[WELCOME] = welcome
        self.stack.addWidget(welcome)
        # the status strip goes under the pages, beside the sidebar
        body = self.layout().itemAt(1).layout()
        idx = body.indexOf(self.stack)
        body.removeWidget(self.stack)
        from PySide6.QtWidgets import QVBoxLayout, QWidget
        col = QWidget()
        v = QVBoxLayout(col)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(self.stack, 1)
        self.strip = StatusStrip(self)
        v.addWidget(self.strip)
        body.insertWidget(idx, col, 1)
        for f in list(self.forms):            # a rebuild drops the old widgets; forms never survive one
            f.done = True
        self.forms.clear()
        self.save_state.dirty_forms.clear()
        self.navigate(self._page_key or "home")
        self._paint_status()

    def navigate(self, key: str):
        if key in PAGE_CLASSES and self.books is None:
            key = WELCOME
        if key == WELCOME and self.books is not None:
            key = "home"
        super().navigate(key)
        page = self.pages.get(key)
        if page is not None and hasattr(page, "refresh"):
            page.refresh()

    def open_settings(self, section: str | None = None):
        if self.forms:
            self.status("Close the open form first (Save or Cancel), then open Settings.")
            return
        super().open_settings(section)

    def _settings_closed(self):
        super()._settings_closed()
        self.refresh()

    @property
    def page(self):
        return self.pages.get(self.current_page)

    # ---- painting --------------------------------------------------------------------------
    def refresh(self):
        p = self.page
        if p is not None and hasattr(p, "refresh"):
            p.refresh()
        self._paint_status()

    def after_change(self):
        self.refresh()

    def _paint_status(self):
        s = getattr(self, "strip", None)
        if s is None:
            return
        try:
            s.status.setText(self.status_msg)
            if self.books:
                s.ledger.setText(os.path.basename(self.books.path))
                s.ledger.setToolTip(self.books.path)
            else:
                s.ledger.setText("No ledger open")
                s.ledger.setToolTip("")
            self._show_save()
        except RuntimeError:
            pass

    # ---- the Saved indicator ---------------------------------------------------------------
    def _on_write(self, event: str):
        self.save_state.write_event(event)
        self._show_save()
        if event == "begin":
            try:
                self.strip.save.repaint()          # paint "Saving..." before the write runs
            except (RuntimeError, AttributeError):
                pass
        elif event == "commit":
            self._settle_timer.start()

    def _settle(self):
        self.save_state.settle()
        self._show_save()

    def form_changed(self, form, dirty: bool):
        self.save_state.form_changed(form, dirty)
        self._show_save()

    def save_text(self) -> str:
        return self.save_state.text()

    def _show_save(self):
        s = getattr(self, "strip", None)
        if s is None:
            return
        state = self.save_state.state
        tone = {SAVED: "good", PENDING: "warn"}.get(state)
        colour = tone_colour(tone).name() if tone else tone_colour(None).name()
        try:
            s.save.setText(self.save_state.text())
            s.save.setStyleSheet(f"color: {colour}; font-weight: 600;" if tone else "")
            s.save.setVisible(bool(self.save_state.text()))
        except RuntimeError:
            pass

    def save_shortcut(self):
        """Ctrl+S: there is nothing to save by hand, so say so plainly (and honestly)."""
        if not self.books:
            return self.status("No ledger open.")
        if self.save_state.state == PENDING:
            return self.status("A form is still open: press Save in it to put that entry in the ledger.")
        self.status("Everything is saved. Each entry goes into the ledger file the moment you confirm it.")

    def status(self, text: str):
        self.status_msg = text
        self._paint_status()

    def tell(self, title: str, text: str, error: bool = False):
        self.status(text.split("\n")[0])
        if self.interactive:
            self.show_message(title, text)

    def confirm(self, title: str, text: str, yes: str, on_yes):
        """Ask first (in the window). Without a person at the keyboard (tests), the answer is yes."""
        if not self.interactive:
            on_yes()
            return
        self.show_message(title, text, [("Cancel", "flat", None), (yes, "primary", on_yes)])

    def _key(self, slot):
        """Window shortcuts don't fire behind an open form or message (the form keeps its own keys)."""
        if self.forms or self.message is not None:
            return
        slot()

    # ---- forms -------------------------------------------------------------------------------
    def open_form(self, form):
        if form not in self.forms:
            self.forms.append(form)
        form.setGeometry(self._overlay_rect())
        self.hide_toast()

    def form_closed(self, form):
        if form in self.forms:
            self.forms.remove(form)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        for f in self.forms:
            f.setGeometry(self._overlay_rect())

    # ---- file pickers (tests replace these) -----------------------------------------------------
    def _ask_new_ledger(self) -> str:
        folder = config.default_ledger_folder()
        p, _ = QFileDialog.getSaveFileName(self, "New ledger", os.path.join(folder, "My shop" + LEDGER_EXT), OPEN_FILTER)
        return p

    def _ask_open_ledger(self) -> str:
        p, _ = QFileDialog.getOpenFileName(self, "Open ledger", config.default_ledger_folder(), OPEN_FILTER)
        return p

    def _ask_save(self, title: str, suggested: str, filt: str) -> str:
        p, _ = QFileDialog.getSaveFileName(self, title, suggested, filt)
        return p

    def _ask_folder(self, title: str) -> str:
        return QFileDialog.getExistingDirectory(self, title)

    def _ask_open(self, title: str, filt: str) -> str:
        p, _ = QFileDialog.getOpenFileName(self, title, "", filt)
        return p

    # ---- ledger files ----------------------------------------------------------------------------
    def open_books(self, path: str) -> bool:
        try:
            b = Books.open(path)
        except BooksError as exc:
            self.tell("Couldn't open the ledger", str(exc), error=True)
            return False
        self._switch_to(b)
        return True

    @staticmethod
    def ledger_name(path: str) -> str:
        """New ledgers always end in .tekledger (added if the name you typed doesn't have it)."""
        return path if is_ledger_path(path) else path + LEDGER_EXT

    def new_books(self, path: str) -> bool:
        path = self.ledger_name(path)
        try:
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
            b = Books.create(path)
        except (BooksError, OSError) as exc:
            self.tell("Couldn't make a new ledger", str(exc), error=True)
            return False
        self._switch_to(b)
        return True

    def _switch_to(self, b: Books):
        if self.books:
            self.books.on_write = None
            self.books.close()
        self.books = b
        b.on_write = self._on_write
        self.save_state.ledger_opened()
        self.selected_tab = None
        self.sel = {k: None for k in self.sel}
        self.settings.remember_ledger(b.path)
        if not self.settings.default_ledger or not os.path.isfile(self.settings.default_ledger):
            self.settings.default_ledger = b.path
        self.save_settings()
        self.setWindowTitle(f"{APP_NAME} · {os.path.basename(b.path)}")
        self.status(f"Opened {b.path}")
        self.navigate("home")

    def new_books_dialog(self):
        p = self._ask_new_ledger()
        if p:
            if os.path.exists(self.ledger_name(p)):
                self.tell("That file already exists", "Pick a new name, or use Open Ledger to open it.", True)
                return
            self.new_books(p)

    def open_books_dialog(self):
        p = self._ask_open_ledger()
        if p:
            self.open_books(p)

    def backup_folder(self) -> str:
        return os.path.join(os.path.dirname(os.path.abspath(self.books.path)), "Backups")

    def backup_now(self, when: dt.datetime | None = None) -> str | None:
        """One click: a full, openable copy in a Backups folder beside the ledger, named with the date and time."""
        if not self.need_books():
            return None
        when = when or dt.datetime.now()
        base = os.path.splitext(os.path.basename(self.books.path))[0]
        folder = self.backup_folder()
        stem = os.path.join(folder, f"{base} backup {when:%Y-%m-%d %H%M%S}")
        dest, n = stem + LEDGER_EXT, 2
        while os.path.exists(dest):
            dest, n = f"{stem} ({n}){LEDGER_EXT}", n + 1
        try:
            os.makedirs(folder, exist_ok=True)
            self.books.backup_to(dest)
        except (BooksError, OSError, sqlite3.Error) as exc:
            self.tell("Couldn't make the backup", str(exc), True)
            return None
        note = ("\n\nA form is still open; what's in it isn't in the copy until you save it."
                if self.save_state.state == PENDING else "")
        self.tell("Backup saved", f"A full copy of your ledger is saved at:\n{dest}{note}")
        self.status(f"Backup saved: {dest}")
        return dest

    def backup_dialog(self, path: str | None = None):
        """Save a Copy As… (Ctrl+Shift+S): a copy is a ledger too, so it can be opened later."""
        if not self.need_books():
            return None
        if path is None:
            base = os.path.splitext(os.path.basename(self.books.path))[0]
            path = self._ask_save("Save a copy of the ledger", f"{base} copy {dates.today()}{LEDGER_EXT}", OPEN_FILTER)
        if not path:
            return None
        path = self.ledger_name(path)
        try:
            self.books.backup_to(path)
        except (BooksError, OSError, sqlite3.Error) as exc:
            self.tell("Couldn't save the copy", str(exc), True)
            return None
        self.tell("Copy saved", f"A full copy of your ledger is saved at:\n{path}")
        self.status(f"Copy saved: {path}")
        return path

    def export_dialog(self):
        if not self.need_books():
            return
        folder = self._ask_folder("Choose a folder for the CSV files")
        if folder:
            self.export_everything(folder)

    def export_everything(self, folder: str) -> list[str]:
        base = os.path.splitext(os.path.basename(self.books.path))[0]
        dest = os.path.join(folder, f"{base} export {dates.today()}")
        n, out = 2, dest
        while os.path.exists(out):
            out, n = f"{dest} ({n})", n + 1
        files = reports.export_everything(self.books, out)
        self.tell("Everything exported", f"{len(files)} files saved in:\n{out}")
        return files

    def import_dialog(self, what: str, path: str | None = None):
        if not self.need_books():
            return None
        if path is None:
            path = self._ask_open("Choose a CSV file", "CSV files (*.csv *.txt);;All files (*)")
        if path:
            try:
                return ImportForm(self, what, path)
            except (BooksError, OSError) as exc:
                self.tell("Couldn't read that file", str(exc), True)
        return None

    def need_books(self) -> bool:
        if not self.books:
            self.tell("No ledger open", "Make a new ledger or open one first (File ▾).")
            return False
        return True

    def contact_for(self, name: str, kind: str) -> int | None:
        """The id for a typed name: an existing person, or a new one added on the spot."""
        name = (name or "").strip()
        if not name or name == NO_ONE:
            return None
        cid = self.books.find_contact(name)
        if cid is None:
            cid = self.books.save_contact(Contact(name, kind))
        else:
            c = self.books.contact(cid)
            if c.kind != kind and c.kind != "both":
                c.kind = "both"
                self.books.save_contact(c)
        return cid

    def fmt(self, cents: int) -> str:
        return money.fmt(cents, self.settings.currency)

    def date_range(self, prefix: str):
        return (self.filters[prefix + "_from"] or "0001-01-01", self.filters[prefix + "_to"] or "9999-12-31")

    # ---- the File menu -------------------------------------------------------------------------------
    def file_menu_items(self):
        """(text, shortcut shown, callback); "recent" is the Recent Ledgers submenu; None a separator line."""
        return [("New Ledger…", "Ctrl+N", self.new_books_dialog),
                ("Open Ledger…", "Ctrl+O", self.open_books_dialog),
                "recent",
                None,
                ("Save", "Ctrl+S", self.save_shortcut),
                ("Back Up Now", "", self.backup_now),
                ("Save a Copy As…", "Ctrl+Shift+S", self.backup_dialog),
                None,
                ("Export Everything to CSV…", "", self.export_dialog),
                ("Import People from CSV…", "", lambda: self.import_dialog("contacts")),
                ("Import Money In & Out from CSV…", "", lambda: self.import_dialog("money")),
                None,
                ("Settings…", "Ctrl+,", self.open_settings),
                ("Check for Updates", "", lambda: self.check_updates(manual=True)),
                ("About TekLedger", "F1", lambda: self.navigate("about")),
                None,
                ("Exit", "Alt+F4", self.close)]

    def build_menu(self, key: str = "file") -> QMenu:
        m = QMenu(self)
        for item in self.file_menu_items():
            if item is None:
                m.addSeparator()
            elif item == "recent":
                sub = m.addMenu("Recent Ledgers")
                for n, p in enumerate(self.settings.recent_ledgers, start=1):
                    sub.addAction(f"{n}  {p}", lambda p=p: self.open_books(p))
                if not self.settings.recent_ledgers:
                    sub.addAction("(none yet)").setEnabled(False)
            else:
                text, accel, cb = item
                act = m.addAction(text + (f"\t{accel}" if accel else ""))
                act.triggered.connect(lambda _=False, c=cb: c())
        return m

    def popup_menu(self, key: str, anchor):
        self._menu = self.build_menu(key)
        self._menu.popup(anchor.mapToGlobal(anchor.rect().bottomLeft()))
        return self._menu

    # ---- page actions: tabs -----------------------------------------------------------------------------
    def open_tab(self, cid):
        if cid:
            self.selected_tab = int(cid)
            self.filters["tabs_open_only"] = self.filters["tabs_open_only"] and \
                self.books.account_balance("owed_to_you", contact_id=int(cid)) > 0
            self.navigate("tabs")

    def pay_selected_tab(self):
        cid = self.selected_tab
        if not cid:
            return self.tell("Pick a tab", "Pick someone in the list first.")
        owed = self.books.account_balance("owed_to_you", contact_id=cid)
        if owed <= 0:
            return self.tell("Nothing owed", f"{self.books.contact(cid).name}'s tab is clear.")
        return PaymentForm(self, "Payment towards a tab", owed, lambda d, amt, note: self.books.pay_tab(cid, d, amt, note),
                           intro=f"{self.books.contact(cid).name} pays. It goes to the oldest charges first.")

    def save_tab_csv(self, path: str | None = None):
        cid = self.selected_tab
        if not cid:
            return None
        name = self.books.contact(cid).name
        if path is None:
            path = self._ask_save("Save tab as CSV", f"Tab {name} {dates.today()}.csv", "CSV files (*.csv)")
        if path:
            rows = [[r.date, r.what, money.plain(r.charge) if r.charge else "", money.plain(r.payment) if r.payment else "",
                     money.plain(r.balance)] for r in self.books.tab(cid)]
            reports.write_csv(path, ["date", "what", "added", "paid", "running_total"], rows)
            self.status(f"Saved {path}")
        return path

    # ---- page actions: money -------------------------------------------------------------------------------
    def _money_row(self):
        return self.money_rows.get(self.sel.get("money"))

    def edit_money(self):
        r = self._money_row()
        if not r:
            return self.status("Pick an entry in the list first.")
        if r.kind == "opening":
            return StartingCashForm(self)
        if not r.editable:
            if r.invoice_id:
                return InvoiceForm(self, self.books.invoice(r.invoice_id))
            if r.bill_id:
                return BillForm(self, self.books.bill(r.bill_id))
        return MoneyForm(self, "in" if r.amount > 0 else "out", r)

    def delete_money(self):
        r = self._money_row()
        if not r:
            return self.status("Pick an entry in the list first.")

        def go():
            self.books.delete_transaction(r.tx_id)
            self.sel["money"] = None
            self.refresh()
        self.confirm("Delete this entry?", f"{r.date}  {self.fmt(abs(r.amount))}  {r.what}\n\n"
                     + ("This un-records a payment, so the amount goes back on what's owed.\n\n"
                        if not r.editable else "") + "Delete it?", "Delete", go)

    # ---- page actions: invoices ------------------------------------------------------------------------------
    def _sel_invoice(self):
        return self.sel.get("invoices")

    def open_invoice(self):
        iid = self._sel_invoice()
        if not iid:
            return self.status("Pick an invoice in the list first.")
        return InvoiceForm(self, self.books.invoice(iid))

    def pay_invoice(self):
        iid = self._sel_invoice()
        if not iid:
            return self.status("Pick an invoice in the list first.")
        inv = self.books.invoice(iid)
        if inv.balance <= 0:
            return self.tell("Already paid", f"{inv.number} is fully paid.")
        return PaymentForm(self, f"Payment for {inv.number}", inv.balance,
                           lambda d, amt, note: self.books.record_invoice_payment(iid, d, amt, note),
                           intro=f"{inv.contact_name} pays towards {inv.number}.")

    def mark_invoice_paid(self):
        iid = self._sel_invoice()
        if iid:
            self.books.mark_invoice_paid(iid, dates.today())
            self.refresh()

    def mark_invoice_unpaid(self):
        iid = self._sel_invoice()
        if iid:
            self.confirm("Mark as not paid?", "This removes the payments recorded for this invoice.", "Mark not paid",
                         lambda: (self.books.mark_invoice_unpaid(iid), self.refresh()))

    def delete_invoice(self):
        iid = self._sel_invoice()
        if not iid:
            return
        inv = self.books.invoice(iid)
        extra = f"\nIts payments ({self.fmt(inv.paid)}) are removed too." if inv.paid else ""

        def go():
            self.books.delete_invoice(iid)
            self.sel["invoices"] = None
            self.refresh()
        self.confirm("Delete invoice?", f"Delete {inv.number} for {inv.contact_name}?{extra}", "Delete", go)

    def invoice_to_pdf(self, invoice_id, path: str | None = None):
        if not invoice_id:
            self.status("Pick an invoice in the list first.")
            return None
        inv = self.books.invoice(invoice_id)
        if path is None:
            folder = os.path.join(config.default_ledger_folder(), "Invoices")
            os.makedirs(folder, exist_ok=True)
            safe = "".join(ch for ch in inv.contact_name if ch.isalnum() or ch in " -_").strip()
            path = self._ask_save("Save invoice as PDF", os.path.join(folder, f"{inv.number} {safe}.pdf"), "PDF (*.pdf)")
            if not path:
                return None
        try:
            invoice_pdf(inv, self.books.contact(inv.contact_id), self.settings.shop(), path)
        except OSError as exc:
            self.tell("Couldn't save the PDF", f"{exc.strerror or exc}. Is it open in another program?", True)
            return None
        self.status(f"Saved {path}")
        if self.interactive:
            self.show_message("PDF saved", f"Saved:\n{path}",
                              [("Close", "flat", None),
                               ("Open it now", "primary", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(path)))])
        return path

    # ---- page actions: bills -----------------------------------------------------------------------------------
    def _sel_bill(self):
        return self.sel.get("bills")

    def edit_bill(self):
        bid = self._sel_bill()
        if not bid:
            return self.status("Pick a bill in the list first.")
        return BillForm(self, self.books.bill(bid))

    def pay_bill(self):
        bid = self._sel_bill()
        if not bid:
            return self.status("Pick a bill in the list first.")
        b = self.books.bill(bid)
        if b.balance <= 0:
            return self.tell("Already paid", "This bill is fully paid.")
        return PaymentForm(self, "Pay a bill", b.balance,
                           lambda d, amt, note: self.books.record_bill_payment(bid, d, amt, note),
                           intro=f"You pay {b.contact_name}" + (f" for {b.description}" if b.description else "") + ".")

    def mark_bill_paid(self):
        bid = self._sel_bill()
        if bid:
            self.books.mark_bill_paid(bid, dates.today())
            self.refresh()

    def mark_bill_unpaid(self):
        bid = self._sel_bill()
        if bid:
            self.confirm("Mark as not paid?", "This removes the payments recorded for this bill.", "Mark not paid",
                         lambda: (self.books.mark_bill_unpaid(bid), self.refresh()))

    def delete_bill(self):
        bid = self._sel_bill()
        if not bid:
            return

        def go():
            self.books.delete_bill(bid)
            self.sel["bills"] = None
            self.refresh()
        self.confirm("Delete bill?", "Delete this bill and any payments recorded for it?", "Delete", go)

    # ---- page actions: people ------------------------------------------------------------------------------------
    def edit_person(self):
        pid = self.sel.get("people")
        if not pid:
            return self.status("Pick a person in the list first.")
        return ContactForm(self, self.books.contact(int(pid)))

    def delete_person(self):
        pid = self.sel.get("people")
        if not pid:
            return
        c = self.books.contact(int(pid))

        def go():
            try:
                self.books.delete_contact(c.id)
            except BooksError as exc:
                return self.tell("Can't delete", str(exc), True)
            self.sel["people"] = None
            self.refresh()
        self.confirm("Delete?", f"Delete {c.name}?", "Delete", go)

    # ---- page actions: reports ---------------------------------------------------------------------------------
    def save_report_csv(self, path: str | None = None):
        rep = self.report
        if rep is None:
            return None
        if path is None:
            path = self._ask_save("Save report as CSV", f"{rep.title} {dates.today()}.csv", "CSV files (*.csv)")
        if path:
            reports.report_csv(rep, path)
            self.status(f"Saved {path}")
        return path

    # ---- settings, links, updates --------------------------------------------------------------------------------
    def update_setting(self, rebuild: bool = False, **changes):
        for k, v in changes.items():
            setattr(self.settings, k, v)
        self.save_settings()
        if rebuild:
            self.rebuild()

    def save_settings(self):
        try:
            self.settings.save()
        except OSError:
            pass

    def choose_logo(self, path: str | None = None):
        if path is None:
            path = self._ask_open("Choose a logo", "Pictures (*.png *.jpg *.jpeg);;All files (*)")
        if path:
            self.update_setting(logo_path=path, rebuild=True)

    def use_open_ledger_at_start(self):
        if self.books:
            self.update_setting(default_ledger=self.books.path, rebuild=True)
        else:
            self.status("No ledger open.")

    def clear_recent(self):
        self.settings.recent_ledgers = []
        self.save_settings()
        self.rebuild()

    def settings_folder(self) -> str:
        return config.config_dir()

    def display_summary(self) -> str:
        scr = self.screen() or QGuiApplication.primaryScreen()
        ap = manager().appearance
        scale = "Auto" if not ap.ui_scale else f"{ap.ui_scale}%"
        if scr is None:
            return f"UI scale {scale}, text {ap.font_size} pt"
        g = scr.geometry()
        dpr = scr.devicePixelRatio()
        return (f"Screen {round(g.width() * dpr)}×{round(g.height() * dpr)} at {dpr * 100:.0f}% Windows scaling, "
                f"UI scale {scale}, text {ap.font_size} pt")

    def about_details(self) -> str:
        from PySide6 import __version__ as pyside_version
        import reportlab
        return "\n".join([f"{APP_NAME} {APP_VERSION}", f"Ledger file: {self.books.path if self.books else 'none open'}",
                          f"Settings folder: {self.settings_folder()}", f"Display: {self.display_summary()}",
                          f"Python {sys.version.split()[0]}, PySide6 {pyside_version}, ReportLab {reportlab.Version}, "
                          f"SQLite {sqlite3.sqlite_version}"])

    def copy_about_details(self):
        QGuiApplication.clipboard().setText(self.about_details())
        self.show_toast("Copied", "TekLedger's version, ledger file and display details are on the clipboard.",
                        [("OK", "primary", None)])

    def open_link(self, url: str):
        QDesktopServices.openUrl(QUrl(url))

    def check_updates(self, manual: bool = True):
        self._set_update_status("Checking GitHub for a newer TekLedger…")
        self._busy += 1

        def work():
            self._update_done.emit(updates.check_latest(), manual)
        threading.Thread(target=work, daemon=True).start()

    def _on_update_result(self, res, manual: bool):
        self._busy -= 1
        self.update_result = res
        self._set_update_status(res.message)
        if res.update_available:
            self.show_toast("A newer TekLedger is out", res.message,
                            [("Later", "flat", None), ("Open the release page", "primary", lambda: self.open_link(res.url))])
        elif manual:
            self.show_toast("Check for updates", res.message, [("OK", "primary", None)])

    def _set_update_status(self, text: str):
        self.update_status = text
        about = self.pages.get("about")
        if about is not None:
            about.update_status.setText(text)
        lb = getattr(self, "w_update_status", None)
        try:
            if lb is not None:
                lb.setText(text)
        except RuntimeError:
            pass

    # ---- window ----------------------------------------------------------------------------------------------
    def _size_to_screen(self):
        scr = QGuiApplication.primaryScreen()
        avail = scr.availableGeometry() if scr else None
        w, h = 1280, 820
        if avail is not None:
            w, h = min(w, avail.width() - 40), min(h, avail.height() - 60)
        self.resize(max(w, self.minimumWidth()), max(h, self.minimumHeight()))

    def closeEvent(self, event):
        if self.save_state.state == PENDING and not self._closing_ok:
            event.ignore()
            if not self.interactive:
                return

            def really():
                self._closing_ok = True
                self.close()
            self.forms and self.forms[-1].raise_()
            self.show_message("A form isn't saved", "A form you've typed into is still open and isn't saved. "
                              "Close anyway?", [("Keep it open", "flat", None), ("Close anyway", "primary", really)])
            return
        self.settings.window_zoomed = self.isMaximized()
        self.save_settings()
        if self.books:
            self.books.on_write = None
            self.books.close()
            self.books = None
        self._settle_timer.stop()
        super().closeEvent(event)

    # ---- for tests -------------------------------------------------------------------------------------------
    def wait_idle(self, timeout: float = 20.0) -> bool:
        import time
        end = time.monotonic() + timeout
        app = QApplication.instance()
        while time.monotonic() < end:
            app.processEvents()
            if self._busy <= 0:
                return True
            time.sleep(0.005)
        return False
