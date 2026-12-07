"""The main window: a side menu of pages (Home, Tabs, Money in & out, Invoices, Bills, People, Reports)."""
from __future__ import annotations

import os
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox

import datetime as dt

from . import (APP_NAME, APP_VERSION, LEDGER_EXT, config, dates, gcguard, is_ledger_path, money,
               reports, scaling, updates)
from . import theme as T
from .db import STATUS_LABELS, Books, BooksError, Contact
from .dialogs import (AboutDialog, BillDialog, CategoriesDialog, ContactDialog, ImportDialog, InvoiceDialog,
                      KIND_LABELS, MoneyDialog, NO_ONE, PaymentDialog, SettingsDialog, StartingCashDialog,
                      TabChargeDialog)
from .pdf import invoice_pdf
from .savestate import PENDING, SAVED, SAVING, SaveState
from .scaling import hair, px
from .settings import Settings
from .ui import Fonts, Tree, apply_styles, combo, entry, label, make_fonts, style_titlebar
from .widgets import FlatButton, StatusPill, logo_image

PAGES = ("Home", "Tabs", "Money in & out", "Invoices", "Bills", "People", "Reports")
PAGE_HINTS = {
    "Home": "How the shop is doing at a glance.",
    "Tabs": "The corkboard: who has a tab, what's on it, and what they've paid.",
    "Money in & out": "Every sale, cost and payment that went through the till.",
    "Invoices": "Invoices and tab charges for customers.",
    "Bills": "Bills from suppliers that you need to pay.",
    "People": "Customers, regulars and suppliers.",
    "Reports": "Pick dates, see the numbers, save them as CSV. Sales on a tab count on the day they're added.",
}
OPEN_TYPES = [("TekTribe Ledger files", "*" + LEDGER_EXT), ("All files", "*.*")]
SAVE_TYPES = [("TekTribe Ledger file", "*" + LEDGER_EXT), ("All files", "*.*")]
SAVED_FLASH_MS = 1500


class App:
    def __init__(self, root: tk.Tk, settings: Settings | None = None, books_path: str | None = None,
                 interactive: bool = True):
        self.root = root
        self.settings = settings or Settings.load()
        self.interactive = interactive          # False in tests: no message boxes or file pickers
        self.books: Books | None = None
        self.page = "Home"
        self.selected_tab: int | None = None
        self.last_dialog = None
        self.report = None
        self.save_state = SaveState()
        self._settle_job = None
        root.bind("<Destroy>", self._on_destroy, add="+")
        self.filters = {"money_preset": "This month", "money_kind": "Everything", "inv_show": "Everything",
                        "bill_show": "Everything", "report": "Money in", "report_preset": "This month",
                        "tabs_open_only": True, "tabs_search": ""}
        self.filters["money_from"], self.filters["money_to"] = dates.month_range()
        self.filters["report_from"], self.filters["report_to"] = dates.month_range()
        root.title(APP_NAME)
        self._set_icon()
        self.apply_scale()
        self.build()
        path = books_path or (self.settings.default_ledger if os.path.isfile(self.settings.default_ledger) else None)
        if path:
            self.open_books(path)
        root.protocol("WM_DELETE_WINDOW", self.quit)

    # ------------------------------------------------------------------ setup
    def _set_icon(self):
        try:
            from .paths import asset
            if os.name == "nt" and os.path.isfile(asset("icon.ico")):
                self.root.iconbitmap(default=asset("icon.ico"))
            img = logo_image(px(64) if scaling.factor() else 64, master=self.root)
            if img:
                self._icon = img
                self.root.iconphoto(True, img)
        except tk.TclError:
            pass

    def apply_scale(self):
        scaling.apply_to_tk(self.root, scaling.resolve(self.root, self.settings.ui_scale))

    def display_summary(self) -> str:
        r = self.root
        return (f"{r.winfo_screenwidth()}×{r.winfo_screenheight()}, scale {int(scaling.factor() * 100)}%, "
                f"DPI awareness: {scaling.AWARENESS}")

    def fmt(self, cents: int) -> str:
        return money.fmt(cents, self.settings.currency)

    def build(self):
        for w in self.root.winfo_children():
            w.destroy()
        T.apply(self.settings.theme)
        self.fonts: Fonts = make_fonts(self.root, self.settings.font_family, self.settings.font_size)
        apply_styles(self.root, self.fonts)
        self._menu()
        f = self.fonts
        side = tk.Frame(self.root, bg=T.VOID_PANEL, width=px(210), highlightthickness=0)
        side.pack(side="left", fill="y")
        tk.Frame(self.root, bg=T.VOID_LINE, width=hair()).pack(side="left", fill="y")
        brand = tk.Frame(side, bg=T.VOID_PANEL)
        brand.pack(fill="x", padx=px(14), pady=(px(16), px(18)))
        self._logo = logo_image(px(40), master=self.root)
        if self._logo:
            tk.Label(brand, image=self._logo, bg=T.VOID_PANEL).pack(side="left", padx=(0, px(10)))
        name = tk.Frame(brand, bg=T.VOID_PANEL)
        name.pack(side="left")
        tk.Label(name, text="TekTribe", bg=T.VOID_PANEL, fg=T.TEXT_MUTED, font=f.small).pack(anchor="w")
        tk.Label(name, text="Ledger", bg=T.VOID_PANEL, fg=T.TEXT, font=f.title).pack(anchor="w")
        self.nav = {}
        for p in PAGES:
            b = tk.Label(side, text=p, bg=T.VOID_PANEL, fg=T.TEXT, font=f.body, anchor="w", padx=px(18), pady=px(9),
                         cursor="hand2")
            b.pack(fill="x")
            b.bind("<ButtonRelease-1>", lambda e, p=p: self.show(p))
            self.nav[p] = b
        foot = tk.Frame(side, bg=T.VOID_PANEL)
        foot.pack(side="bottom", fill="x", padx=px(14), pady=px(14))
        FlatButton(foot, "Settings", self.open_settings, "ghost", f.body).pack(fill="x")
        FlatButton(foot, "About", lambda: AboutDialog(self), "ghost", f.body).pack(fill="x", pady=(px(6), 0))

        main = tk.Frame(self.root, bg=T.VOID)
        main.pack(side="left", fill="both", expand=True)
        head = tk.Frame(main, bg=T.VOID)
        head.pack(fill="x", padx=px(24), pady=(px(18), px(6)))
        titles = tk.Frame(head, bg=T.VOID)
        titles.pack(side="left", fill="x", expand=True)
        self.title = tk.Label(titles, text="", bg=T.VOID, fg=T.TEXT, font=f.title, anchor="w")
        self.title.pack(fill="x")
        self.hint = tk.Label(titles, text="", bg=T.VOID, fg=T.TEXT_MUTED, font=f.small, anchor="w")
        self.hint.pack(fill="x")
        self.pill = StatusPill(head, f.small)
        self.pill.pack(side="right")
        self.content = tk.Frame(main, bg=T.VOID)
        self.content.pack(fill="both", expand=True, padx=px(24), pady=(px(8), 0))
        foot = tk.Frame(main, bg=T.VOID)
        # packed before the page so a small window squeezes the page, never the status line
        foot.pack(side="bottom", fill="x", padx=px(24), pady=(px(4), px(10)), before=self.content)
        self.save_label = tk.Label(foot, text="", bg=T.VOID, fg=T.TEXT_MUTED, font=f.small, anchor="e")
        self.save_label.pack(side="right", padx=(px(12), 0))
        self.statusbar = tk.Label(foot, text="", bg=T.VOID, fg=T.TEXT_MUTED, font=f.small, anchor="w")
        self.statusbar.pack(side="left", fill="x", expand=True)
        if not self.settings.geometry:
            area = scaling.work_area(self.root)
            w, h = min(px(1180), area[2] - px(40)), min(px(760), area[3] - px(60))
            self.root.geometry(f"{w}x{h}")
        else:
            self.root.geometry(self.settings.geometry)
        self.root.minsize(min(px(860), scaling.work_area(self.root)[2]), min(px(560), scaling.work_area(self.root)[3]))
        style_titlebar(self.root, T.PALETTE.get("dark", True))
        self.refresh()
        self._show_save()

    # File menu: (label, shortcut shown, key bindings, command); None is a separator line.
    def file_menu_items(self):
        return [("New Ledger\u2026", "Ctrl+N", ("<Control-n>", "<Control-N>"), self.new_books_dialog),
                ("Open Ledger\u2026", "Ctrl+O", ("<Control-o>", "<Control-O>"), self.open_books_dialog),
                "recent",
                None,
                ("Save", "Ctrl+S", ("<Control-s>",), self.save_shortcut),
                ("Back Up Now", "", (), self.backup_now),
                ("Save a Copy As\u2026", "Ctrl+Shift+S", ("<Control-S>",), self.backup_dialog),
                None,
                ("Export Everything to CSV\u2026", "", (), self.export_dialog),
                ("Import People from CSV\u2026", "", (), lambda: self.import_dialog("contacts")),
                ("Import Money In & Out from CSV\u2026", "", (), lambda: self.import_dialog("money")),
                None,
                ("Settings\u2026", "", (), self.open_settings),
                None,
                ("Exit", "Alt+F4", (), self.quit)]

    def _menu(self):
        f = self.fonts
        m = tk.Menu(self.root, font=f.body, tearoff=False)
        fm = tk.Menu(m, tearoff=False, font=f.body)
        for item in self.file_menu_items():
            if item is None:
                fm.add_separator()
            elif item == "recent":
                self.recent_menu = tk.Menu(fm, tearoff=False, font=f.body)
                fm.add_cascade(label="Recent Ledgers", menu=self.recent_menu)
            else:
                text, accel, keys, cmd = item
                fm.add_command(label=text, accelerator=accel, command=cmd)
                for k in keys:                 # only the main window: an open form keeps its own keys
                    self.root.bind(k, lambda e, cmd=cmd: (cmd(), "break")[1])
        m.add_cascade(label="File", menu=fm, underline=0)
        hm = tk.Menu(m, tearoff=False, font=f.body)
        hm.add_command(label="Check for Updates", command=self.check_updates)
        hm.add_command(label="About TekTribe Ledger", command=lambda: AboutDialog(self))
        m.add_cascade(label="Help", menu=hm, underline=0)
        self.root.config(menu=m)
        self.file_menu = fm
        self._fill_recent()

    def _fill_recent(self):
        self.recent_menu.delete(0, "end")
        for n, p in enumerate(self.settings.recent_ledgers, start=1):
            self.recent_menu.add_command(label=f"{n}  {p}", underline=0 if n < 10 else -1,
                                         command=lambda p=p: self.open_books(p))
        if not self.settings.recent_ledgers:
            self.recent_menu.add_command(label="(none yet)", state="disabled")

    # ------------------------------------------------------------------ the Saved indicator
    def _on_write(self, event: str):
        self.save_state.write_event(event)
        self._show_save()
        if event == "begin":
            try:
                self.save_label.update_idletasks()      # paint "Saving..." before the write runs
            except tk.TclError:
                pass
        elif event == "commit":
            if self._settle_job:
                self.root.after_cancel(self._settle_job)
            self._settle_job = self.root.after(SAVED_FLASH_MS, self._settle)

    def _on_destroy(self, event):
        if event.widget is self.root and self._settle_job:
            try:
                self.root.after_cancel(self._settle_job)
            except tk.TclError:
                pass
            self._settle_job = None

    def _settle(self):
        self._settle_job = None
        self.save_state.settle()
        self._show_save()

    def form_changed(self, form, dirty: bool):
        self.save_state.form_changed(form, dirty)
        self._show_save()

    def _show_save(self):
        lbl = getattr(self, "save_label", None)
        if lbl is None:
            return
        s = self.save_state.state
        color = {SAVED: T.TEAL, PENDING: T.AMBER, SAVING: T.TEXT_MUTED}.get(s, T.TEXT_MUTED)
        try:
            lbl.config(text=self.save_state.text(), fg=color)
        except tk.TclError:
            pass

    def save_shortcut(self):
        """Ctrl+S: there is nothing to save by hand, so say so plainly (and honestly)."""
        if not self.books:
            return self.status("No ledger open.")
        if self.save_state.state == PENDING:
            return self.status("A form is still open: press Save in it to put that entry in the ledger.")
        self.status("Everything is saved. Each entry goes into the ledger file the moment you confirm it.")

    def status(self, text: str):
        self.statusbar.config(text=text)

    def tell(self, title, text, error=False):
        self.status(text.split("\n")[0])
        if self.interactive:
            (messagebox.showerror if error else messagebox.showinfo)(title, text, parent=self.root)

    def confirm(self, title, text) -> bool:
        return True if not self.interactive else messagebox.askyesno(title, text, parent=self.root)

    # ------------------------------------------------------------------ ledger files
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
        self.settings.remember_ledger(b.path)
        if not self.settings.default_ledger or not os.path.isfile(self.settings.default_ledger):
            self.settings.default_ledger = b.path
        self.save_settings()
        self._fill_recent()
        self.root.title(f"{APP_NAME} · {os.path.basename(b.path)}")
        self.show("Home")
        self._show_save()

    def new_books_dialog(self):
        folder = config.default_ledger_folder()
        p = filedialog.asksaveasfilename(parent=self.root, title="New ledger", initialdir=folder,
                                         initialfile="My shop" + LEDGER_EXT, defaultextension=LEDGER_EXT,
                                         filetypes=SAVE_TYPES, confirmoverwrite=True)
        if p:
            if os.path.exists(self.ledger_name(p)):
                self.tell("That file already exists", "Pick a new name, or use Open Ledger to open it.", True)
                return
            self.new_books(p)

    def open_books_dialog(self):
        p = filedialog.askopenfilename(parent=self.root, title="Open ledger", filetypes=OPEN_TYPES,
                                       initialdir=config.default_ledger_folder())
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
        except (BooksError, OSError, sqlite_errors()) as exc:
            self.tell("Couldn't make the backup", str(exc), True)
            return None
        note = ("\n\nA form is still open; what's in it isn't in the copy until you save it."
                if self.save_state.state == PENDING else "")
        self.tell("Backup saved", f"A full copy of your ledger is saved at:\n{dest}{note}")
        self.status(f"Backup saved: {dest}")
        return dest

    def backup_dialog(self):
        if not self.need_books():
            return
        base = os.path.splitext(os.path.basename(self.books.path))[0]
        p = filedialog.asksaveasfilename(parent=self.root, title="Save a copy of the ledger",
                                         initialfile=f"{base} copy {dates.today()}{LEDGER_EXT}",
                                         defaultextension=LEDGER_EXT, filetypes=SAVE_TYPES)
        if p:
            p = self.ledger_name(p)                    # a copy is a ledger too, so it can be opened later
            try:
                self.books.backup_to(p)
                self.tell("Copy saved", f"A full copy of your ledger is saved at:\n{p}")
                self.status(f"Copy saved: {p}")
            except (BooksError, OSError, sqlite_errors()) as exc:
                self.tell("Couldn't save the copy", str(exc), True)

    def export_dialog(self):
        if not self.need_books():
            return
        folder = filedialog.askdirectory(parent=self.root, title="Choose a folder for the CSV files")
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

    def import_dialog(self, what: str):
        if not self.need_books():
            return
        p = filedialog.askopenfilename(parent=self.root, title="Choose a CSV file",
                                       filetypes=[("CSV files", "*.csv *.txt"), ("All files", "*.*")])
        if p:
            try:
                ImportDialog(self, what, p)
            except (BooksError, OSError) as exc:
                self.tell("Couldn't read that file", str(exc), True)

    def need_books(self) -> bool:
        if not self.books:
            self.tell("No ledger open", "Make a new ledger or open one first (File menu).")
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

    # ------------------------------------------------------------------ settings, updates, quit
    def save_settings(self):
        try:
            self.settings.save()
        except OSError:
            pass

    def open_settings(self):
        SettingsDialog(self)

    def apply_settings(self, s: Settings):
        self.settings = s
        self.save_settings()
        self.root.after_idle(self._rebuild)

    def _rebuild(self):
        self.apply_scale()
        self.build()

    def check_updates(self, quiet: bool = False):
        def work():
            with gcguard.paused():
                res = updates.check_latest()
            self._update_result = res

        self._update_result = None
        threading.Thread(target=work, daemon=True).start()

        def poll():
            res = self._update_result
            if res is None:
                self.root.after(200, poll)
                return
            if quiet and not res.update_available:
                return
            if res.update_available and self.interactive:
                if messagebox.askyesno("Update available", res.message + "\n\nOpen the download page?",
                                       parent=self.root):
                    import webbrowser
                    webbrowser.open(res.url)
            else:
                self.tell("Updates", res.message)
        self.root.after(200, poll)

    def quit(self):
        if self.save_state.state == PENDING and not self.confirm(
                "A form isn't saved", "A form you've typed into is still open and isn't saved. Close anyway?"):
            return
        try:
            if self.root.state() == "normal":
                self.settings.geometry = ""     # sized fresh to the screen each start
            self.save_settings()
        finally:
            if self.books:
                self.books.close()
            self.root.destroy()

    # ------------------------------------------------------------------ pages
    def after_change(self):
        self.refresh()

    def show(self, page: str):
        self.page = page
        self.refresh()

    def refresh(self):
        for w in self.content.winfo_children():
            w.destroy()
        for p, b in self.nav.items():
            on = p == self.page and self.books is not None
            b.config(bg=T.TEAL_DIM if on else T.VOID_PANEL, fg=T.ICE if on else (T.TEXT if self.books else T.DISABLED_FG))
        if self.books:
            self.pill.show(os.path.basename(self.books.path), True)
            self.title.config(text=self.page)
            self.hint.config(text=PAGE_HINTS[self.page])
            getattr(self, "page_" + self.page.lower().replace(" & ", "_").replace(" ", "_"))(self.content)
        else:
            self.pill.show("No ledger open", False)
            self.title.config(text="Welcome")
            self.hint.config(text="A free ledger for your shop. Everything stays on this PC.")
            self.page_welcome(self.content)

    def toolbar(self, parent, buttons, right=()):
        bar = tk.Frame(parent, bg=T.VOID)
        bar.pack(fill="x", pady=(0, px(10)))
        for i, (text, cmd, kind) in enumerate(buttons):
            FlatButton(bar, text, cmd, kind, self.fonts.bold if kind == "primary" else self.fonts.body).pack(
                side="left", padx=(0, px(8)))
        for text, cmd, kind in right:
            FlatButton(bar, text, cmd, kind, self.fonts.body).pack(side="right", padx=(px(8), 0))
        return bar

    def card(self, parent, title, value, sub="", color=None):
        c = tk.Frame(parent, bg=T.VOID_PANEL, highlightthickness=hair(), highlightbackground=T.VOID_LINE)
        tk.Label(c, text=title.upper(), bg=T.VOID_PANEL, fg=T.TEXT_MUTED, font=self.fonts.head, anchor="w").pack(
            fill="x", padx=px(14), pady=(px(10), 0))
        tk.Label(c, text=value, bg=T.VOID_PANEL, fg=color or T.TEXT, font=self.fonts.big, anchor="w").pack(
            fill="x", padx=px(14))
        tk.Label(c, text=sub, bg=T.VOID_PANEL, fg=T.TEXT_MUTED, font=self.fonts.small, anchor="w").pack(
            fill="x", padx=px(14), pady=(0, px(10)))
        return c

    def page_welcome(self, parent):
        f = self.fonts
        box = tk.Frame(parent, bg=T.VOID_PANEL, highlightthickness=hair(), highlightbackground=T.VOID_LINE)
        box.pack(fill="x", pady=px(10))
        label(box, "Your ledger lives in one file on this PC. You own it: copy it, back it up, open it anywhere. "
              "Every entry is saved the moment you confirm it. No account, no subscription, nothing locked.", f.body, wraplength=px(640)).pack(
            fill="x", padx=px(18), pady=(px(16), px(10)))
        row = tk.Frame(box, bg=T.VOID_PANEL)
        row.pack(fill="x", padx=px(18), pady=(0, px(16)))
        FlatButton(row, "New Ledger", self.new_books_dialog, "primary", f.bold).pack(side="left")
        FlatButton(row, "Open Ledger\u2026", self.open_books_dialog, "secondary", f.body).pack(side="left", padx=px(8))
        if self.settings.recent_ledgers:
            label(parent, "RECENT LEDGERS", f.head, muted=True).pack(fill="x", pady=(px(14), px(4)))
            for p in self.settings.recent_ledgers:
                FlatButton(parent, p, lambda p=p: self.open_books(p), "bare", f.body, anchor="w").pack(fill="x")

    # Home -------------------------------------------------------------
    def page_home(self, parent):
        b, f = self.books, self.fonts
        start, end = dates.month_range()
        inc = reports.money_in(b, start, end).totals["Total money in"]
        exp = reports.money_out(b, start, end).totals["Total money out"]
        tabs = b.tabs()
        owed = sum(t.owed_to_you for t in tabs)
        you_owe = sum(t.you_owe for t in tabs)
        till = b.account_balance("till")
        self.toolbar(parent, [("+ Money in", lambda: MoneyDialog(self, "in"), "primary"),
                              ("+ Money out", lambda: MoneyDialog(self, "out"), "secondary"),
                              ("+ Add to a tab", lambda: TabChargeDialog(self), "secondary"),
                              ("+ New invoice", lambda: InvoiceDialog(self), "secondary")])
        cards = tk.Frame(parent, bg=T.VOID)
        cards.pack(fill="x")
        month = dates.today()[:7]
        items = [("Money in this month", self.fmt(inc), f"{month} · sales, incl. on tabs", T.TEAL),
                 ("Money out this month", self.fmt(exp), f"{month} · costs and bills", None),
                 ("Net this month", self.fmt(inc - exp), "in minus out", T.TEAL if inc >= exp else T.AMBER),
                 ("Owed to you", self.fmt(owed), f"{sum(1 for t in tabs if t.owed_to_you)} open tabs", T.GOLD),
                 ("You owe", self.fmt(you_owe), "unpaid bills", T.AMBER if you_owe else None),
                 ("In the till & bank", self.fmt(till),
                  "now" if b.starting_cash()[1] else "set Starting cash on Money in & out", None)]
        for i, (t, v, s, c) in enumerate(items):
            self.card(cards, t, v, s, c).grid(row=i // 3, column=i % 3, sticky="nsew", padx=(0, px(10)), pady=(0, px(10)))
            cards.columnconfigure(i % 3, weight=1)
        lower = tk.Frame(parent, bg=T.VOID)
        lower.pack(fill="both", expand=True)
        left = tk.Frame(lower, bg=T.VOID)
        left.pack(side="left", fill="both", expand=True, padx=(0, px(10)))
        label(left, "BIGGEST TABS", f.head, muted=True, bg=T.VOID).pack(fill="x", pady=(0, px(4)))
        t1 = Tree(left, [("name", "Name", 180, "w"), ("owes", "Owes you", 110, "e")], f, height=6)
        t1.pack(fill="both", expand=True)
        top = sorted([t for t in tabs if t.owed_to_you], key=lambda t: -t.owed_to_you)[:10]
        t1.fill([(t.contact_id, (t.name, self.fmt(t.owed_to_you)), ()) for t in top])
        t1.tv.bind("<Double-1>", lambda e: self._open_tab(t1.selected()))
        right = tk.Frame(lower, bg=T.VOID)
        right.pack(side="left", fill="both", expand=True)
        label(right, "LATEST MONEY IN & OUT", f.head, muted=True, bg=T.VOID).pack(fill="x", pady=(0, px(4)))
        t2 = Tree(right, [("date", "Date", 100, "center"), ("what", "What", 170, "w"), ("amt", "Amount", 110, "e")],
                  f, height=6)
        t2.pack(fill="both", expand=True)
        t2.fill([(r.tx_id, (r.date, r.what + (f" · {r.contact_name}" if r.contact_name else ""),
                            ("+" if r.amount > 0 else "") + self.fmt(r.amount)), ("good",) if r.amount > 0 else ())
                 for r in b.money_rows()[:12]])

    def _open_tab(self, cid):
        if cid:
            self.selected_tab = int(cid)
            self.show("Tabs")

    # Tabs (the corkboard) ---------------------------------------------
    def page_tabs(self, parent):
        b, f = self.books, self.fonts
        self.toolbar(parent, [("+ Add to a tab", lambda: TabChargeDialog(self, self.selected_tab), "primary"),
                              ("Record a payment", self.pay_selected_tab, "secondary"),
                              ("New invoice", lambda: InvoiceDialog(self, contact_id=self.selected_tab), "secondary"),
                              ("Save tab as CSV", self.save_tab_csv, "secondary")])
        body = tk.Frame(parent, bg=T.VOID)
        body.pack(fill="both", expand=True)
        left = tk.Frame(body, bg=T.VOID)
        left.pack(side="left", fill="both", padx=(0, px(12)))
        flt = tk.Frame(left, bg=T.VOID)
        flt.pack(fill="x", pady=(0, px(6)))
        self.v_tab_search = tk.StringVar(value=self.filters["tabs_search"])
        label(flt, "Find", f.body, muted=True, bg=T.VOID).pack(side="left", padx=(0, px(6)))
        e = entry(flt, self.v_tab_search, f.body, 14)
        e.pack(side="left", fill="x", expand=True)
        self.v_open_only = tk.BooleanVar(value=self.filters["tabs_open_only"])
        cb = tk.Checkbutton(flt, text="Open tabs only", variable=self.v_open_only, bg=T.VOID, fg=T.TEXT,
                            selectcolor=T.VOID_RAISED, activebackground=T.VOID, activeforeground=T.TEXT, font=f.small,
                            highlightthickness=0, bd=0,
                            command=self._tabs_filter)
        cb.pack(side="left", padx=(px(8), 0))
        self.tabs_tree = Tree(left, [("name", "Name", 180, "w"), ("owes", "On the tab", 110, "e")], f, height=6)
        self.tabs_tree.pack(fill="both", expand=True)
        self.tabs_tree.tv.bind("<<TreeviewSelect>>", lambda e: self._tab_selected())
        self.v_tab_search.trace_add("write", lambda *_: self._tabs_filter())
        self.tab_detail = tk.Frame(body, bg=T.VOID)
        self.tab_detail.pack(side="left", fill="both", expand=True)
        self._tabs_filter()

    def _tabs_filter(self):
        self.filters["tabs_search"] = self.v_tab_search.get()
        self.filters["tabs_open_only"] = bool(self.v_open_only.get())
        q = self.v_tab_search.get().strip().lower()
        rows = [r for r in self.books.tabs(include_settled=True)
                if (r.owed_to_you if self.v_open_only.get() else (r.kind in ("customer", "both") or r.owed_to_you))
                and q in r.name.lower()]
        self.tabs_tree.fill([(r.contact_id, (r.name, self.fmt(r.owed_to_you)), ("warn",) if r.owed_to_you else ())
                             for r in rows])
        if self.selected_tab and self.tabs_tree.tv.exists(str(self.selected_tab)):
            self.tabs_tree.select(self.selected_tab)
        elif rows:
            self.tabs_tree.select(rows[0].contact_id)
        self._tab_selected()

    def _tab_selected(self):
        iid = self.tabs_tree.selected()
        for w in self.tab_detail.winfo_children():
            w.destroy()
        f = self.fonts
        if not iid:
            msg = ("No open tabs. Untick “Open tabs only” to see everyone, or use “+ Add to a tab”."
                   if self.books.contacts("customer") else "")
            label(self.tab_detail, msg or "No tabs yet. Use \u201c+ Add to a tab\u201d to put something on someone's tab.",
                  f.body, muted=True, bg=T.VOID).pack(fill="x", pady=px(20))
            return
        self.selected_tab = int(iid)
        c = self.books.contact(self.selected_tab)
        bal = self.books.account_balance("owed_to_you", contact_id=c.id)
        head = tk.Frame(self.tab_detail, bg=T.VOID_PANEL, highlightthickness=hair(), highlightbackground=T.VOID_LINE)
        head.pack(fill="x")
        l = tk.Frame(head, bg=T.VOID_PANEL)
        l.pack(side="left", fill="x", expand=True, padx=px(14), pady=px(10))
        tk.Label(l, text=c.name, bg=T.VOID_PANEL, fg=T.TEXT, font=f.title, anchor="w").pack(fill="x")
        tk.Label(l, text=" · ".join(x for x in (c.phone, c.email) if x) or KIND_LABELS[c.kind], bg=T.VOID_PANEL,
                 fg=T.TEXT_MUTED, font=f.small, anchor="w").pack(fill="x")
        r = tk.Frame(head, bg=T.VOID_PANEL)
        r.pack(side="right", padx=px(14), pady=px(10))
        tk.Label(r, text="ON THE TAB", bg=T.VOID_PANEL, fg=T.TEXT_MUTED, font=f.head, anchor="e").pack(fill="x")
        tk.Label(r, text=self.fmt(bal), bg=T.VOID_PANEL, fg=T.GOLD if bal else T.TEAL, font=f.big, anchor="e").pack(fill="x")
        label(self.tab_detail, "WHAT'S ON THE TAB (OLDEST FIRST)", f.head, muted=True, bg=T.VOID).pack(
            fill="x", pady=(px(10), px(4)))
        tree = Tree(self.tab_detail, [("date", "Date", 96, "center"), ("what", "What", 200, "w"),
                                      ("charge", "Added", 86, "e"), ("paid", "Paid", 86, "e"),
                                      ("bal", "Tab total", 96, "e")], f, height=6)
        tree.pack(fill="both", expand=True)
        rows = self.books.tab(c.id)
        tree.fill([(n, (r.date, r.what, self.fmt(r.charge) if r.charge else "", self.fmt(r.payment) if r.payment else "",
                        self.fmt(r.balance)), ("good",) if r.payment else ()) for n, r in enumerate(rows)])
        self._tab_rows = rows
        tree.tv.bind("<Double-1>", lambda e: self._open_tab_row(tree.selected()))
        sup = self.books.tab(c.id, "you_owe")
        if sup:
            label(self.tab_detail, f"YOU OWE {c.name.upper()}: {self.fmt(sup[-1].balance)} (see Bills)", f.head,
                  muted=True, bg=T.VOID).pack(fill="x", pady=(px(8), 0))

    def _open_tab_row(self, n):
        if n is None:
            return
        r = self._tab_rows[int(n)]
        if r.invoice_id:
            InvoiceDialog(self, self.books.invoice(r.invoice_id))

    def pay_selected_tab(self):
        cid = self.selected_tab
        if not cid:
            return self.tell("Pick a tab", "Pick someone in the list first.")
        owed = self.books.account_balance("owed_to_you", contact_id=cid)
        if owed <= 0:
            return self.tell("Nothing owed", f"{self.books.contact(cid).name}'s tab is clear.")
        PaymentDialog(self, "Payment towards a tab", owed,
                      lambda d, amt, note: self.books.pay_tab(cid, d, amt, note),
                      intro=f"{self.books.contact(cid).name} pays. It goes to the oldest charges first.")

    def save_tab_csv(self, path: str | None = None):
        cid = self.selected_tab
        if not cid:
            return
        name = self.books.contact(cid).name
        if path is None:
            path = filedialog.asksaveasfilename(parent=self.root, title="Save tab as CSV", defaultextension=".csv",
                                                initialfile=f"Tab {name} {dates.today()}.csv",
                                                filetypes=[("CSV files", "*.csv")])
        if path:
            rows = [[r.date, r.what, money.plain(r.charge) if r.charge else "", money.plain(r.payment) if r.payment else "",
                     money.plain(r.balance)] for r in self.books.tab(cid)]
            reports.write_csv(path, ["date", "what", "added", "paid", "running_total"], rows)
            self.status(f"Saved {os.path.basename(path)}")
        return path

    # Money in & out ---------------------------------------------------
    def date_filter(self, parent, prefix: str, on_change):
        f = self.fonts
        bar = tk.Frame(parent, bg=T.VOID)
        v_p = tk.StringVar(value=self.filters[prefix + "_preset"])
        v_from, v_to = tk.StringVar(value=self.filters[prefix + "_from"]), tk.StringVar(value=self.filters[prefix + "_to"])
        label(bar, "Dates", f.body, muted=True, bg=T.VOID).pack(side="left", padx=(0, px(6)))
        cb = combo(bar, v_p, dates.PRESETS, f.body, 12)
        cb.pack(side="left")
        e1 = entry(bar, v_from, f.body, 11)
        e1.pack(side="left", padx=(px(8), px(4)))
        label(bar, "to", f.body, muted=True, bg=T.VOID).pack(side="left")
        e2 = entry(bar, v_to, f.body, 11)
        e2.pack(side="left", padx=(px(4), px(8)))

        def preset(_e=None):
            if v_p.get() != "Custom":
                a, z = dates.preset_range(v_p.get())
                if v_p.get() == "Everything":
                    a, z = "", ""
                v_from.set(a)
                v_to.set(z)
            apply()

        def apply(_e=None):
            try:
                a = dates.parse_date(v_from.get()) if v_from.get().strip() else ""
                z = dates.parse_date(v_to.get()) if v_to.get().strip() else ""
            except dates.DateError as exc:
                return self.status(str(exc))
            self.filters[prefix + "_preset"] = v_p.get()
            self.filters[prefix + "_from"], self.filters[prefix + "_to"] = a, z
            on_change()

        def typed(_e=None):
            v_p.set("Custom")
            apply()
        cb.bind("<<ComboboxSelected>>", preset)
        e1.bind("<Return>", typed)
        e2.bind("<Return>", typed)
        FlatButton(bar, "Show", typed, "secondary", f.small).pack(side="left")
        return bar

    def _range(self, prefix):
        return (self.filters[prefix + "_from"] or "0001-01-01", self.filters[prefix + "_to"] or "9999-12-31")

    def page_money_in_out(self, parent):
        f = self.fonts
        self.toolbar(parent, [("+ Money in", lambda: MoneyDialog(self, "in"), "primary"),
                              ("+ Money out", lambda: MoneyDialog(self, "out"), "secondary"),
                              ("Change", self.edit_money, "secondary"), ("Delete", self.delete_money, "secondary")],
                     right=[("Import CSV...", lambda: self.import_dialog("money"), "ghost"),
                            ("Categories...", lambda: CategoriesDialog(self), "ghost"),
                            ("Starting cash...", lambda: StartingCashDialog(self), "ghost")])
        flt = tk.Frame(parent, bg=T.VOID)
        flt.pack(fill="x", pady=(0, px(8)))
        self.date_filter(flt, "money", self._money_fill).pack(side="left")
        v_kind = tk.StringVar(value=self.filters["money_kind"])
        cb = combo(flt, v_kind, ["Everything", "Money in", "Money out"], f.body, 12)
        cb.pack(side="right")
        cb.bind("<<ComboboxSelected>>", lambda e: (self.filters.__setitem__("money_kind", v_kind.get()), self._money_fill()))
        label(flt, "Show", f.body, muted=True, bg=T.VOID).pack(side="right", padx=px(6))
        self.money_tree = Tree(parent, [("date", "Date", 100, "center"), ("dir", "In / out", 80, "center"),
                                        ("amt", "Amount", 110, "e"), ("what", "What", 200, "w"),
                                        ("who", "Who", 160, "w"), ("note", "Note", 220, "w")], f, height=6)
        self.money_tree.pack(fill="both", expand=True)
        self.money_tree.tv.bind("<Double-1>", lambda e: self.edit_money())
        self.money_totals = label(parent, "", f.bold, bg=T.VOID)
        self.money_totals.pack(fill="x", pady=(px(6), 0))
        self._money_fill()

    def _money_fill(self):
        kind = {"Money in": "in", "Money out": "out"}.get(self.filters["money_kind"])
        rows = self.books.money_rows(*self._range("money"), kind=kind)
        self._money_rows = {str(r.tx_id): r for r in rows}
        self.money_tree.fill([(r.tx_id, (r.date, "In" if r.amount > 0 else "Out", self.fmt(abs(r.amount)), r.what,
                                         r.contact_name, r.note), ("good",) if r.amount > 0 else ()) for r in rows])
        i = sum(r.amount for r in rows if r.amount > 0)
        o = -sum(r.amount for r in rows if r.amount < 0)
        self.money_totals.config(text=f"{len(rows)} entries · Into the till {self.fmt(i)} · "
                                      f"Out of the till {self.fmt(o)} · Difference {self.fmt(i - o)}")

    def edit_money(self):
        r = self._money_rows.get(self.money_tree.selected() or "")
        if not r:
            return
        if r.kind == "opening":
            return StartingCashDialog(self)
        if not r.editable:
            if r.invoice_id:
                return InvoiceDialog(self, self.books.invoice(r.invoice_id))
            if r.bill_id:
                return BillDialog(self, self.books.bill(r.bill_id))
        MoneyDialog(self, "in" if r.amount > 0 else "out", r)

    def delete_money(self):
        r = self._money_rows.get(self.money_tree.selected() or "")
        if r and self.confirm("Delete this entry?", f"{r.date}  {self.fmt(abs(r.amount))}  {r.what}\n\n"
                              + ("This un-records a payment, so the amount goes back on what's owed.\n\n"
                                 if not r.editable else "") + "Delete it?"):
            self.books.delete_transaction(r.tx_id)
            self.refresh()

    # Invoices ---------------------------------------------------------
    def page_invoices(self, parent):
        f = self.fonts
        self.toolbar(parent, [("+ New invoice", lambda: InvoiceDialog(self), "primary"),
                              ("Open", self.open_invoice, "secondary"),
                              ("Record payment", self.pay_invoice, "secondary"),
                              ("Mark paid", self.mark_invoice_paid, "secondary"),
                              ("Mark not paid", self.mark_invoice_unpaid, "secondary"),
                              ("Save PDF", lambda: self.invoice_to_pdf(self._sel_invoice()), "secondary"),
                              ("Delete", self.delete_invoice, "secondary")])
        flt = tk.Frame(parent, bg=T.VOID)
        flt.pack(fill="x", pady=(0, px(8)))
        v = tk.StringVar(value=self.filters["inv_show"])
        label(flt, "Show", f.body, muted=True, bg=T.VOID).pack(side="left", padx=(0, px(6)))
        cb = combo(flt, v, ["Everything", "Not paid yet", "Paid"], f.body, 14)
        cb.pack(side="left")
        cb.bind("<<ComboboxSelected>>", lambda e: (self.filters.__setitem__("inv_show", v.get()), self.refresh()))
        self.inv_tree = Tree(parent, [("num", "Number", 100, "w"), ("date", "Date", 100, "center"),
                                      ("who", "Customer", 190, "w"), ("total", "Total", 110, "e"),
                                      ("paid", "Paid", 110, "e"), ("owed", "Still owed", 110, "e"),
                                      ("status", "Status", 100, "center")], f, height=6)
        self.inv_tree.pack(fill="both", expand=True)
        self.inv_tree.tv.bind("<Double-1>", lambda e: self.open_invoice())
        invs = self.books.invoices()
        show = self.filters["inv_show"]
        invs = [i for i in invs if show == "Everything" or (show == "Paid") == (i.balance <= 0)]
        self.inv_tree.fill([(i.id, (i.number, i.date, i.contact_name, self.fmt(i.total), self.fmt(i.paid),
                                    self.fmt(i.balance), STATUS_LABELS[i.status]),
                             {"paid": ("good",), "overdue": ("warn",)}.get(i.status, ())) for i in invs])
        owed = sum(i.balance for i in invs)
        label(parent, f"{len(invs)} invoices · still owed {self.fmt(owed)}", f.bold, bg=T.VOID).pack(
            fill="x", pady=(px(6), 0))

    def _sel_invoice(self):
        iid = self.inv_tree.selected() if hasattr(self, "inv_tree") and self.inv_tree.winfo_exists() else None
        return int(iid) if iid else None

    def open_invoice(self):
        if self._sel_invoice():
            InvoiceDialog(self, self.books.invoice(self._sel_invoice()))

    def pay_invoice(self):
        iid = self._sel_invoice()
        if not iid:
            return
        inv = self.books.invoice(iid)
        if inv.balance <= 0:
            return self.tell("Already paid", f"{inv.number} is fully paid.")
        PaymentDialog(self, f"Payment for {inv.number}", inv.balance,
                      lambda d, amt, note: self.books.record_invoice_payment(iid, d, amt, note),
                      intro=f"{inv.contact_name} pays towards {inv.number}.")

    def mark_invoice_paid(self):
        iid = self._sel_invoice()
        if iid:
            self.books.mark_invoice_paid(iid, dates.today())
            self.refresh()

    def mark_invoice_unpaid(self):
        iid = self._sel_invoice()
        if iid and self.confirm("Mark as not paid?", "This removes the payments recorded for this invoice."):
            self.books.mark_invoice_unpaid(iid)
            self.refresh()

    def delete_invoice(self):
        iid = self._sel_invoice()
        if not iid:
            return
        inv = self.books.invoice(iid)
        extra = f"\nIts payments ({self.fmt(inv.paid)}) are removed too." if inv.paid else ""
        if self.confirm("Delete invoice?", f"Delete {inv.number} for {inv.contact_name}?{extra}"):
            self.books.delete_invoice(iid)
            self.refresh()

    def invoice_to_pdf(self, invoice_id, path: str | None = None):
        if not invoice_id:
            return None
        inv = self.books.invoice(invoice_id)
        if path is None:
            folder = os.path.join(config.default_ledger_folder(), "Invoices")
            os.makedirs(folder, exist_ok=True)
            safe = "".join(ch for ch in inv.contact_name if ch.isalnum() or ch in " -_").strip()
            path = filedialog.asksaveasfilename(parent=self.root, title="Save invoice as PDF", initialdir=folder,
                                                initialfile=f"{inv.number} {safe}.pdf", defaultextension=".pdf",
                                                filetypes=[("PDF", "*.pdf")])
            if not path:
                return None
        try:
            invoice_pdf(inv, self.books.contact(inv.contact_id), self.settings.shop(), path)
        except OSError as exc:
            self.tell("Couldn't save the PDF", f"{exc.strerror or exc}. Is it open in another program?", True)
            return None
        self.status(f"Saved {path}")
        if self.interactive and os.name == "nt" and messagebox.askyesno("PDF saved", f"Saved:\n{path}\n\nOpen it now?",
                                                                        parent=self.root):
            os.startfile(path)  # noqa: S606 (opens the user's own PDF in their viewer)
        return path

    # Bills ------------------------------------------------------------
    def page_bills(self, parent):
        f = self.fonts
        self.toolbar(parent, [("+ New bill", lambda: BillDialog(self), "primary"),
                              ("Change", self.edit_bill, "secondary"),
                              ("Record payment", self.pay_bill, "secondary"),
                              ("Mark paid", self.mark_bill_paid, "secondary"),
                              ("Mark not paid", self.mark_bill_unpaid, "secondary"),
                              ("Delete", self.delete_bill, "secondary")])
        flt = tk.Frame(parent, bg=T.VOID)
        flt.pack(fill="x", pady=(0, px(8)))
        v = tk.StringVar(value=self.filters["bill_show"])
        label(flt, "Show", f.body, muted=True, bg=T.VOID).pack(side="left", padx=(0, px(6)))
        cb = combo(flt, v, ["Everything", "Not paid yet", "Paid"], f.body, 14)
        cb.pack(side="left")
        cb.bind("<<ComboboxSelected>>", lambda e: (self.filters.__setitem__("bill_show", v.get()), self.refresh()))
        self.bill_tree = Tree(parent, [("date", "Date", 100, "center"), ("who", "Supplier", 170, "w"),
                                       ("ref", "Bill no.", 90, "w"), ("what", "What for", 190, "w"),
                                       ("amt", "Amount", 100, "e"), ("owed", "Still owed", 100, "e"),
                                       ("due", "Pay by", 100, "center"), ("status", "Status", 90, "center")], f, height=6)
        self.bill_tree.pack(fill="both", expand=True)
        self.bill_tree.tv.bind("<Double-1>", lambda e: self.edit_bill())
        bills = self.books.bills()
        show = self.filters["bill_show"]
        bills = [b for b in bills if show == "Everything" or (show == "Paid") == (b.balance <= 0)]
        self.bill_tree.fill([(b.id, (b.date, b.contact_name, b.reference, b.description, self.fmt(b.amount),
                                     self.fmt(b.balance), b.due_date, STATUS_LABELS[b.status]),
                              {"paid": ("good",), "overdue": ("warn",)}.get(b.status, ())) for b in bills])
        label(parent, f"{len(bills)} bills · you still owe {self.fmt(sum(b.balance for b in bills))}", f.bold,
              bg=T.VOID).pack(fill="x", pady=(px(6), 0))

    def _sel_bill(self):
        iid = self.bill_tree.selected()
        return int(iid) if iid else None

    def edit_bill(self):
        if self._sel_bill():
            BillDialog(self, self.books.bill(self._sel_bill()))

    def pay_bill(self):
        bid = self._sel_bill()
        if not bid:
            return
        b = self.books.bill(bid)
        if b.balance <= 0:
            return self.tell("Already paid", "This bill is fully paid.")
        PaymentDialog(self, "Pay a bill", b.balance, lambda d, amt, note: self.books.record_bill_payment(bid, d, amt, note),
                      intro=f"You pay {b.contact_name}" + (f" for {b.description}" if b.description else "") + ".")

    def mark_bill_paid(self):
        if self._sel_bill():
            self.books.mark_bill_paid(self._sel_bill(), dates.today())
            self.refresh()

    def mark_bill_unpaid(self):
        if self._sel_bill() and self.confirm("Mark as not paid?", "This removes the payments recorded for this bill."):
            self.books.mark_bill_unpaid(self._sel_bill())
            self.refresh()

    def delete_bill(self):
        bid = self._sel_bill()
        if bid and self.confirm("Delete bill?", "Delete this bill and any payments recorded for it?"):
            self.books.delete_bill(bid)
            self.refresh()

    # People -----------------------------------------------------------
    def page_people(self, parent):
        f = self.fonts
        self.toolbar(parent, [("+ Add a person", lambda: ContactDialog(self), "primary"),
                              ("Change", self.edit_person, "secondary"), ("Delete", self.delete_person, "secondary"),
                              ("Open their tab", lambda: self._open_tab(self.people_tree.selected()), "secondary")],
                     right=[("Import CSV...", lambda: self.import_dialog("contacts"), "ghost")])
        self.people_tree = Tree(parent, [("name", "Name", 190, "w"), ("kind", "Type", 150, "w"),
                                         ("phone", "Phone", 130, "w"), ("email", "Email", 200, "w"),
                                         ("owes", "Owes you", 100, "e"), ("owe", "You owe", 100, "e")], f, height=6)
        self.people_tree.pack(fill="both", expand=True)
        self.people_tree.tv.bind("<Double-1>", lambda e: self.edit_person())
        bal = {t.contact_id: t for t in self.books.tabs(include_settled=True)}
        people = self.books.contacts()
        self.people_tree.fill([(c.id, (c.name, KIND_LABELS[c.kind], c.phone, c.email,
                                       self.fmt(bal[c.id].owed_to_you) if c.id in bal and bal[c.id].owed_to_you else "",
                                       self.fmt(bal[c.id].you_owe) if c.id in bal and bal[c.id].you_owe else ""), ())
                               for c in people])
        label(parent, f"{len(people)} people and businesses", f.bold, bg=T.VOID).pack(fill="x", pady=(px(6), 0))

    def edit_person(self):
        iid = self.people_tree.selected()
        if iid:
            ContactDialog(self, self.books.contact(int(iid)))

    def delete_person(self):
        iid = self.people_tree.selected()
        if not iid:
            return
        c = self.books.contact(int(iid))
        if self.confirm("Delete?", f"Delete {c.name}?"):
            try:
                self.books.delete_contact(c.id)
            except BooksError as exc:
                return self.tell("Can't delete", str(exc), True)
            self.refresh()

    # Reports ----------------------------------------------------------
    def page_reports(self, parent):
        f = self.fonts
        bar = tk.Frame(parent, bg=T.VOID)
        bar.pack(fill="x", pady=(0, px(10)))
        v = tk.StringVar(value=self.filters["report"])
        label(bar, "Report", f.body, muted=True, bg=T.VOID).pack(side="left", padx=(0, px(6)))
        cb = combo(bar, v, list(reports.REPORTS), f.body, 14)
        cb.pack(side="left", padx=(0, px(16)))
        cb.bind("<<ComboboxSelected>>", lambda e: (self.filters.__setitem__("report", v.get()), self._report_fill()))
        self.date_filter(bar, "report", self._report_fill).pack(side="left")
        FlatButton(bar, "Save as CSV...", self.save_report_csv, "primary", f.bold).pack(side="right")
        self.report_area = tk.Frame(parent, bg=T.VOID)
        self.report_area.pack(fill="both", expand=True)
        self._report_fill()

    def _report_fill(self):
        for w in self.report_area.winfo_children():
            w.destroy()
        rep = reports.run(self.books, self.filters["report"], *self._range("report"))
        self.report = rep
        cols = [(f"c{i}", c or "Item", 260 if i == 0 else 150, "w" if i not in rep.money_cols else "e")
                for i, c in enumerate(rep.columns)]
        tot = tk.Frame(self.report_area, bg=T.VOID)
        tot.pack(side="bottom", fill="x", pady=(px(8), 0))
        tree = Tree(self.report_area, cols, self.fonts, height=6)
        tree.pack(fill="both", expand=True)
        tree.fill([(n, [self.fmt(c) if i in rep.money_cols else c for i, c in enumerate(r)], ())
                   for n, r in enumerate(rep.rows)])
        self.report_tree = tree
        when = (f"on {rep.end}" if rep.title == "Who owes what" else f"{rep.start} to {rep.end}")
        when = when.replace("0001-01-01", "the start").replace("9999-12-31", "today")
        for k, val in rep.totals.items():
            self.card(tot, k, self.fmt(val), when, T.GOLD).pack(side="left", padx=(0, px(10)))
        if rep.note:
            label(tot, rep.note.replace("9999-12-31", "today"), self.fonts.small, muted=True, bg=T.VOID,
                  wraplength=px(420)).pack(side="left", padx=(px(6), 0))

    def save_report_csv(self, path: str | None = None):
        rep = self.report
        if rep is None:
            return None
        if path is None:
            path = filedialog.asksaveasfilename(parent=self.root, title="Save report as CSV", defaultextension=".csv",
                                                initialfile=f"{rep.title} {dates.today()}.csv",
                                                filetypes=[("CSV files", "*.csv")])
        if path:
            reports.report_csv(rep, path)
            self.status(f"Saved {path}")
        return path


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["--diagnose"]:
        from .diagnose import run
        return run(argv[1] if len(argv) > 1 else None)
    scaling.make_dpi_aware()
    root = tk.Tk()
    root.withdraw()
    books = next((a for a in argv if is_ledger_path(a)), None)
    app = App(root, books_path=books)
    root.deiconify()
    if app.settings.check_updates_on_start:
        root.after(1500, lambda: app.check_updates(quiet=True))
    root.mainloop()
    return 0


def sqlite_errors():
    import sqlite3
    return sqlite3.Error
