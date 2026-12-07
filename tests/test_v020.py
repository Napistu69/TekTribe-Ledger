"""0.2.0: the TekTribe Ledger name, .tekledger as the only file type, New/Open, the Saved indicator, Back Up Now.

GUI parts need a display (xvfb-run -a on Linux) and skip without one. Every ledger here is invented sample data."""
import ast
import datetime as dt
import hashlib
import importlib.util
import json
import os
import re
import shutil
import sqlite3
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from unittest import mock

import fixtures
import tektribe_ledger
from tektribe_ledger import APP_NAME, LEDGER_EXT, URL_GITHUB, URL_OVERSEER, config, is_ledger_path
from tektribe_ledger.db import APPLICATION_ID, Books, BooksError
from tektribe_ledger.savestate import NO_LEDGER, PENDING, SAVED, SAVING, SaveState
from tektribe_ledger.settings import Settings

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "tektribe_ledger"
MADE_BY_010 = Path(__file__).resolve().parent / "data" / "made-by-0.1.0.tektomes"   # a real file from 0.1.0
OLD_NAME = re.compile(r"(?i)tomes|\btome\b")      # not "customer"
# The only places the old name may appear in the package: finding (never changing) 0.1's settings file.
ALLOWED_OLD = {("config.py", "Tomes"), ("config.py", "default_tomes"), ("config.py", "recent_tomes")}


def sha(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def rows(path) -> dict:
    """Every row of every table: two files with equal rows hold the same books."""
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        names = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        return {n: con.execute(f'SELECT * FROM "{n}" ORDER BY rowid').fetchall() for n in names}
    finally:
        con.close()


class Rename(unittest.TestCase):
    def test_product_name_links_and_package(self):
        self.assertEqual(APP_NAME, "TekTribe Ledger")
        self.assertEqual(tektribe_ledger.APP_VERSION, "0.2.0")
        self.assertEqual(URL_GITHUB, "https://github.com/Napistu69/TekTribe-Ledger")
        self.assertEqual(URL_OVERSEER, "https://overseer.ae")
        self.assertIsNone(importlib.util.find_spec("tektribe_tomes"))
        self.assertFalse((ROOT / "tektribe_tomes").exists())
        self.assertIn("name='TekTribeLedger'", (ROOT / "tektribe_ledger.spec").read_text(encoding="utf-8")
                      .replace('"', "'").replace(" ", ""))
        self.assertIn("TekTribeLedger.exe", (ROOT / "build_windows.ps1").read_text(encoding="utf-8"))

    def test_no_string_in_the_app_says_tomes(self):
        """Every text the app can show is a string in the package (docstrings aside). None says the old name."""
        found = []
        for f in sorted(PKG.glob("*.py")):
            tree = ast.parse(f.read_text(encoding="utf-8"))
            docs = {id(n.body[0].value) for n in ast.walk(tree)
                    if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef)) and n.body
                    and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
            for n in ast.walk(tree):
                if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs:
                    if OLD_NAME.search(n.value) and (f.name, n.value) not in ALLOWED_OLD:
                        found.append(f"{f.name}:{n.lineno}: {n.value!r}")
        self.assertEqual(found, [])

    def test_readme_and_notice_use_the_new_name(self):
        for name in ("README.md", "NOTICE"):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertIn("TekTribe Ledger", text)
            self.assertEqual([l for l in text.splitlines() if OLD_NAME.search(l)], [], name)

    def test_changelog_has_dated_020_entry(self):
        self.assertIn("## 0.2.0 - 2026-12-07", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))


class OnlyTekledger(unittest.TestCase):
    """.tektomes is kept for a different TekTribe file type later: the Ledger never treats it as a ledger."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="ledger-ext-")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_only_tekledger_counts_as_a_ledger(self):
        self.assertEqual(LEDGER_EXT, ".tekledger")
        for p in ("shop.tekledger", r"C:\Users\x\My Shop.TEKLEDGER"):
            self.assertTrue(is_ledger_path(p), p)
        for p in ("shop.tektomes", "shop.TEKTOMES", "shop.tekledger.tektomes", "shop.db", "shop"):
            self.assertFalse(is_ledger_path(p), p)
        self.assertFalse(hasattr(tektribe_ledger, "LEGACY_EXT"))

    def test_new_files_carry_the_ledger_marker(self):
        b = Books.create(os.path.join(self.dir, "new.tekledger"))
        self.assertEqual(b.application_id, APPLICATION_ID)
        self.assertEqual(APPLICATION_ID, 0x54544C47)                   # "TTLG"
        b.close()
        Books.open(os.path.join(self.dir, "new.tekledger")).close()

    def test_a_tektomes_file_is_refused_and_left_alone(self):
        self.assertTrue(MADE_BY_010.is_file())
        p = os.path.join(self.dir, "old.tektomes")
        shutil.copy2(MADE_BY_010, p)
        before = sha(p)
        with self.assertRaises(BooksError) as cm:
            Books.open(p)
        self.assertIn(".tekledger", str(cm.exception))
        self.assertEqual(sha(p), before)
        with self.assertRaises(BooksError):
            Books.create(os.path.join(self.dir, "fresh.tektomes"))
        self.assertFalse(os.path.exists(os.path.join(self.dir, "fresh.tektomes")))

    def test_old_marker_is_refused_even_when_renamed(self):
        """A 0.1.0 file given a .tekledger name still has the old marker inside: refused, not changed."""
        p = os.path.join(self.dir, "renamed.tekledger")
        shutil.copy2(MADE_BY_010, p)
        con = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
        self.assertEqual(con.execute("PRAGMA application_id").fetchone()[0], 0x54544B54)   # "TTKT", 0.1.0's
        con.close()
        before = sha(p)
        with self.assertRaises(BooksError) as cm:
            Books.open(p)
        self.assertIn("not a TekTribe Ledger file", str(cm.exception))
        self.assertEqual(sha(p), before)
        self.assertEqual(sorted(os.listdir(self.dir)), ["renamed.tekledger"])     # no journal or temp left


class SettingsMove(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="ledger-cfg-")
        self.env = dict(os.environ)
        self.new = os.path.join(self.dir, "Ledger", "config.json")
        self.old = os.path.join(self.dir, "Tomes", "config.json")
        os.environ["TEKTRIBE_LEDGER_CONFIG"] = self.new
        os.environ["TEKTRIBE_LEDGER_LEGACY_CONFIG"] = self.old

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.env)
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_folder_is_tektribe_ledger(self):
        os.environ.pop("TEKTRIBE_LEDGER_CONFIG")
        os.environ.pop("TEKTRIBE_LEDGER_LEGACY_CONFIG")
        os.environ["APPDATA"] = os.path.join(self.dir, "Roaming")
        self.assertEqual(Path(config.config_path()).parts[-3:], ("TekTribe", "Ledger", "config.json"))
        self.assertEqual(Path(config.legacy_config_path()).parts[-3:], ("TekTribe", "Tomes", "config.json"))

    def test_old_settings_seed_once_old_file_untouched_and_no_tektomes_links(self):
        os.makedirs(os.path.dirname(self.old))
        with open(self.old, "w", encoding="utf-8") as fh:
            json.dump({"shop_name": "Corner Market", "theme": "emerald",
                       "default_tomes": r"C:\shop\Corner Market.tektomes",
                       "recent_tomes": [r"C:\shop\Corner Market.tektomes", r"C:\shop\new.tekledger"]}, fh)
        before = sha(self.old)
        s = Settings.load()
        self.assertEqual(s.shop_name, "Corner Market")
        self.assertEqual(s.default_ledger, "")                          # a .tektomes is never a start-up file
        self.assertEqual(s.recent_ledgers, [r"C:\shop\new.tekledger"])
        self.assertTrue(os.path.isfile(self.new))
        self.assertEqual(sha(self.old), before)
        s.shop_name = "Changed"
        s.save()
        self.assertEqual(Settings.load().shop_name, "Changed")          # the new file wins from now on
        self.assertEqual(sha(self.old), before)

    def test_tests_never_read_real_old_settings(self):
        os.environ.pop("TEKTRIBE_LEDGER_LEGACY_CONFIG")
        self.assertIsNone(config.legacy_config_path())


class SaveStateModel(unittest.TestCase):
    def test_states(self):
        s = SaveState()
        self.assertEqual((s.state, s.text()), (NO_LEDGER, ""))
        s.ledger_opened()
        self.assertEqual(s.state, SAVED)
        self.assertTrue(s.text().startswith("All changes saved"))
        s.write_event("begin")
        self.assertEqual((s.state, s.text()), (SAVING, "Saving\u2026"))
        s.write_event("commit", dt.datetime(2026, 12, 7, 14, 30))
        self.assertEqual(s.text(), "Saved \u2713")
        s.settle()
        self.assertEqual(s.text(), "All changes saved \u2713 \u00b7 last change 14:30")

    def test_an_open_changed_form_is_never_called_saved(self):
        s = SaveState()
        s.ledger_opened()
        form = object()
        s.form_changed(form, True)
        self.assertEqual(s.state, PENDING)
        self.assertFalse(s.is_saved)
        self.assertIn("Not saved yet", s.text())
        s.write_event("begin")
        s.write_event("rollback")                    # its save failed: still pending, not "saved"
        self.assertEqual(s.state, PENDING)
        s.form_changed(form, False)
        self.assertEqual(s.state, SAVED)


def _display_ok():
    try:
        tk.Tk().destroy()
        return True
    except tk.TclError:
        return False


HAVE_DISPLAY = _display_ok()


def pump(root, n=3):
    for _ in range(n):
        root.update()
        root.update_idletasks()


def all_widgets(w):
    yield w
    for c in w.winfo_children():
        yield from all_widgets(c)


@unittest.skipUnless(HAVE_DISPLAY, "no display (use xvfb-run -a)")
class GuiV020(unittest.TestCase):
    def setUp(self):
        from tektribe_ledger.gui import App
        self.env = dict(os.environ)
        self.dir = tempfile.mkdtemp(prefix="ledger-gui-")
        os.environ["TEKTRIBE_LEDGER_CONFIG"] = os.path.join(self.dir, "cfg", "config.json")
        b = fixtures.tmp_books(self.dir)
        self.path = b.path
        b.close()
        self.root = tk.Tk()
        self.app = App(self.root, Settings(shop_name="Corner Market"), self.path, interactive=False)
        pump(self.root)

    def tearDown(self):
        try:
            if self.app.books:
                self.app.books.close()
            self.root.destroy()
        except tk.TclError:
            pass
        os.environ.clear()
        os.environ.update(self.env)
        shutil.rmtree(self.dir, ignore_errors=True)

    def indicator(self) -> str:
        return self.app.save_label.cget("text")

    def shown_texts(self):
        out = [self.root.title()]
        for w in all_widgets(self.root):
            try:
                out.append(w.cget("text"))
            except tk.TclError:
                pass
            if isinstance(w, tk.Menu):
                for i in range(w.index("end") + 1 if w.index("end") is not None else 0):
                    for opt in ("label", "accelerator"):
                        try:
                            out.append(w.entrycget(i, opt))
                        except tk.TclError:
                            pass
        return [str(t) for t in out if t]

    # ---- name and menu
    def test_every_window_says_ledger_never_tomes(self):
        from tektribe_ledger.dialogs import AboutDialog, SettingsDialog
        from tektribe_ledger.gui import PAGES
        texts = []
        for p in PAGES:
            self.app.show(p)
            pump(self.root)
            texts += self.shown_texts()
        self.assertIn("TekTribe Ledger", self.root.title())
        for cls in (AboutDialog, SettingsDialog):
            d = cls(self.app)
            pump(self.root)
            texts += [str(t) for w in all_widgets(d.win) for t in [_text(w)] if t] + [d.win.title()]
            d.cancel()
        self.app.books.close()
        self.app.books = None
        self.app.show("Home")
        pump(self.root)
        texts += self.shown_texts()
        self.assertEqual([t for t in texts if OLD_NAME.search(t)], [])
        self.assertTrue(any("Ledger" in t for t in texts))

    def test_about_and_settings_link_to_the_ledger_repo(self):
        from tektribe_ledger.dialogs import AboutDialog, SettingsDialog
        for cls in (AboutDialog, SettingsDialog):
            d = cls(self.app)
            pump(self.root)
            texts = " ".join(str(_text(w)) for w in all_widgets(d.win))
            links = [str(getattr(w, "url", "")) for w in all_widgets(d.win)]
            d.cancel()
            with self.subTest(dialog=cls.__name__):
                self.assertTrue(URL_GITHUB in texts or URL_GITHUB in links or "GitHub" in texts)
                self.assertTrue("overseer.ae" in texts or URL_OVERSEER in links)

    def test_file_menu_items_and_shortcuts(self):
        fm = self.app.file_menu
        items = {fm.entrycget(i, "label"): fm.entrycget(i, "accelerator")
                 for i in range(fm.index("end") + 1) if fm.type(i) in ("command", "cascade")}
        self.assertEqual(items["New Ledger\u2026"], "Ctrl+N")
        self.assertEqual(items["Open Ledger\u2026"], "Ctrl+O")
        self.assertIn("Recent Ledgers", items)
        self.assertIn("Back Up Now", items)
        self.assertIn("Save a Copy As\u2026", items)
        self.assertIn("Export Everything to CSV\u2026", items)
        labels = list(items)
        self.assertLess(labels.index("Open Ledger\u2026"), labels.index("Back Up Now"))
        self.assertLess(labels.index("Back Up Now"), labels.index("Export Everything to CSV\u2026"))

    def test_open_dialog_offers_only_tekledger(self):
        from tektribe_ledger import gui
        patterns = " ".join(p for _, p in gui.OPEN_TYPES + gui.SAVE_TYPES)
        self.assertIn("*.tekledger", patterns)
        self.assertNotIn("tektomes", patterns)

    def test_ctrl_n_makes_a_new_tekledger(self):
        target = os.path.join(self.dir, "Second shop")
        with mock.patch("tektribe_ledger.gui.filedialog.asksaveasfilename", return_value=target) as ask:
            self.root.focus_force()
            self.root.event_generate("<Control-n>")
            pump(self.root)
        self.assertTrue(ask.called)
        self.assertEqual(self.app.books.path, os.path.abspath(target + ".tekledger"))
        self.assertEqual(self.app.books.application_id, APPLICATION_ID)
        self.assertIn("Second shop.tekledger", self.root.title())
        self.assertEqual(self.app.settings.recent_ledgers[0], os.path.abspath(target + ".tekledger"))
        self.assertTrue(self.indicator().startswith("All changes saved"))
        self.assertIn("*.tekledger", str(ask.call_args.kwargs["filetypes"]))

    def test_new_refuses_an_existing_file(self):
        told = []
        with mock.patch("tektribe_ledger.gui.filedialog.asksaveasfilename", return_value=self.path), \
                mock.patch.object(self.app, "tell", side_effect=lambda *a, **k: told.append(a)):
            self.app.new_books_dialog()
        self.assertEqual(os.path.abspath(self.app.books.path), os.path.abspath(self.path))
        self.assertEqual(told[0][0], "That file already exists")

    def test_ctrl_o_opens_a_tekledger(self):
        other = fixtures.tmp_books(self.dir, "other.tekledger")
        other_path = other.path
        other.close()
        before = sha(other_path)
        with mock.patch("tektribe_ledger.gui.filedialog.askopenfilename", return_value=other_path) as ask:
            self.root.focus_force()
            self.root.event_generate("<Control-o>")
            pump(self.root)
        self.assertTrue(ask.called)
        self.assertNotIn("tektomes", str(ask.call_args.kwargs["filetypes"]))
        self.assertEqual(os.path.abspath(self.app.books.path), os.path.abspath(other_path))
        self.assertIn("other.tekledger", self.root.title())
        self.app.books.close()
        self.app.books = None
        self.assertEqual(sha(other_path), before)                      # opening never changes a file

    def test_a_tektomes_is_not_opened_by_the_app(self):
        p = os.path.join(self.dir, "old.tektomes")
        shutil.copy2(MADE_BY_010, p)
        before = sha(p)
        self.assertFalse(self.app.open_books(p))
        self.assertEqual(os.path.abspath(self.app.books.path), os.path.abspath(self.path))   # still the same one
        self.assertEqual(sha(p), before)
        from tektribe_ledger import gui
        with mock.patch.object(gui, "App") as app_cls, mock.patch.object(gui.tk, "Tk"), \
                mock.patch.object(gui.Settings, "load", return_value=Settings()):
            try:
                gui.main(["TekTribeLedger.exe", p])
            except SystemExit:
                pass
        if app_cls.called:
            self.assertIsNone(app_cls.call_args.args[2] if len(app_cls.call_args.args) > 2
                              else app_cls.call_args.kwargs.get("books_path"))

    # ---- the Saved indicator
    def test_indicator_follows_a_real_write(self):
        seen = []
        original = self.app._on_write

        def spy(event):
            original(event)
            seen.append((event, self.indicator()))
        self.app.books.on_write = spy
        self.assertTrue(self.indicator().startswith("All changes saved"))
        cat = self.app.books.find_or_add_category("Sales", "in")
        self.app.books.record_money("in", "2026-12-07", 1234, cat, note="test")
        self.assertEqual(seen[0], ("begin", "Saving\u2026"))
        self.assertEqual(seen[-1], ("commit", "Saved \u2713"))
        self.app._settle()
        self.assertTrue(self.indicator().startswith("All changes saved \u2713 \u00b7 last change"))

    def test_failed_write_changes_nothing_and_never_shows_saving(self):
        before = rows(self.path)
        with self.assertRaises(Exception):
            self.app.books.record_money("in", "2026-12-07", 1234, 999999, note="no such category")
        self.assertNotEqual(self.indicator(), "Saving\u2026")
        self.assertEqual(self.app.save_state.state, SAVED)
        self.assertEqual(rows(self.path), before)

    def test_unsaved_form_shows_not_saved_until_saved(self):
        from tektribe_ledger.dialogs import MoneyDialog
        d = MoneyDialog(self.app, "in")
        pump(self.root)
        self.assertTrue(self.indicator().startswith("All changes saved"))   # opened, nothing typed yet
        d.v_amount.set("12.")                                              # half filled
        pump(self.root)
        self.assertIn("Not saved yet", self.indicator())
        before = rows(self.path)
        d.v_amount.set("12.50")
        d.ok()
        pump(self.root)
        self.assertTrue(d.done)
        self.assertNotIn("Not saved yet", self.indicator())
        self.assertNotEqual(rows(self.path), before)                       # it really went into the file
        self.app._settle()
        self.assertTrue(self.indicator().startswith("All changes saved"))

    def test_saving_through_a_form_reads_saving_then_saved(self):
        """Found on the PC: the moment a form's entry landed, the corner said "Not saved yet" (the form only
        stopped counting as unsaved when its window closed, after the write)."""
        from tektribe_ledger.dialogs import InvoiceDialog, MoneyDialog
        seen = []
        original = self.app._on_write

        def spy(event):
            original(event)
            seen.append((event, self.indicator()))
        self.app.books.on_write = spy
        d = MoneyDialog(self.app, "in")
        d.v_amount.set("12.50")
        self.assertEqual(self.app.save_state.state, PENDING)
        d.ok()
        self.assertTrue(d.done)
        self.assertEqual(seen, [("begin", "Saving\u2026"), ("commit", "Saved \u2713")])
        seen.clear()
        d = InvoiceDialog(self.app)                     # a new customer: two writes (the person, then the invoice)
        d.v_who.set("Brand New Customer")
        d.lines[0]["desc"].set("Honey")
        d.lines[0]["price"].set("12.99")
        d.ok()
        self.assertTrue(d.done)
        self.assertEqual([e for e, _ in seen], ["begin", "commit", "begin", "commit"])
        self.assertTrue(all(text in ("Saving\u2026", "Saved \u2713") for _, text in seen), seen)

    def test_a_form_whose_save_fails_stays_not_saved(self):
        from tektribe_ledger.dialogs import MoneyDialog
        d = MoneyDialog(self.app, "in")
        d.v_amount.set("abc")
        d.ok()                                                            # refused: the form stays open
        pump(self.root)
        self.assertFalse(d.done)
        self.assertIn("Not saved yet", self.indicator())
        d.cancel()
        pump(self.root)
        self.assertTrue(self.indicator().startswith("All changes saved"))

    def test_invoice_lines_and_notes_count_as_changes(self):
        from tektribe_ledger.dialogs import InvoiceDialog
        d = InvoiceDialog(self.app)
        pump(self.root)
        self.assertEqual(self.app.save_state.state, SAVED)
        d.add_line()
        self.assertEqual(self.app.save_state.state, PENDING)
        d.cancel()
        d = InvoiceDialog(self.app)
        d.lines[-1]["desc"].set("Honey")                                   # a field in a line from the start
        self.assertEqual(self.app.save_state.state, PENDING)
        d.cancel()
        d = InvoiceDialog(self.app)
        d.t_notes.insert("end", "deliver Friday")
        pump(self.root)
        self.assertEqual(self.app.save_state.state, PENDING)
        d.cancel()
        self.assertEqual(self.app.save_state.state, SAVED)

    def test_settings_and_about_never_mark_the_ledger_unsaved(self):
        from tektribe_ledger.dialogs import AboutDialog, SettingsDialog
        d = SettingsDialog(self.app)
        d.v["shop_name"].set("Another name")
        self.assertEqual(self.app.save_state.state, SAVED)
        d.cancel()
        AboutDialog(self.app).cancel()
        self.assertEqual(self.app.save_state.state, SAVED)

    def test_import_waiting_is_not_saved(self):
        from tektribe_ledger.dialogs import ImportDialog
        csv = os.path.join(self.dir, "people.csv")
        Path(csv).write_text("Name,Phone\nNew Person,555-0100\n", encoding="utf-8")
        d = ImportDialog(self.app, "contacts", csv)
        self.assertEqual(self.app.save_state.state, PENDING)
        d.cancel()
        self.assertEqual(self.app.save_state.state, SAVED)

    def test_ctrl_s_tells_the_truth(self):
        from tektribe_ledger.dialogs import MoneyDialog
        self.app.save_shortcut()
        self.assertIn("Everything is saved", self.app.statusbar.cget("text"))
        d = MoneyDialog(self.app, "in")
        d.v_note.set("half")
        self.app.save_shortcut()
        self.assertIn("still open", self.app.statusbar.cget("text"))
        d.cancel()

    def test_closing_with_an_unsaved_form_asks_first(self):
        from tektribe_ledger.dialogs import MoneyDialog
        d = MoneyDialog(self.app, "in")
        d.v_note.set("half")
        with mock.patch.object(self.app, "confirm", return_value=False) as ask:
            self.app.quit()
        self.assertTrue(ask.called)
        self.assertTrue(self.root.winfo_exists())                         # still open
        d.cancel()

    def test_indicator_is_readable_in_every_theme(self):
        from tektribe_ledger import theme as T
        for name in T.PRESETS:
            T.apply(name)
            for fg in (T.TEAL, T.AMBER, T.TEXT_MUTED):
                with self.subTest(theme=name, fg=fg):
                    self.assertGreaterEqual(_contrast(fg, T.VOID), 3.0)

    # ---- Back Up Now
    def test_backup_now_writes_an_openable_timestamped_copy(self):
        before = sha(self.path)
        when = dt.datetime(2026, 12, 7, 14, 30, 5)
        dest = self.app.backup_now(when)
        self.assertEqual(os.path.basename(dest), "shop backup 2026-12-07 143005.tekledger")
        self.assertEqual(os.path.dirname(dest), os.path.join(self.dir, "Backups"))
        self.assertEqual(sha(self.path), before)                          # the ledger itself is only read
        self.assertEqual(rows(dest), rows(self.path))
        with Books.open(dest) as b:
            self.assertEqual(b.application_id, APPLICATION_ID)
            self.assertEqual(b.unbalanced(), [])
        again = self.app.backup_now(when)                                 # same second: never overwrites
        self.assertTrue(again.endswith("143005 (2).tekledger"))
        self.assertEqual(sorted(os.listdir(os.path.dirname(dest))),
                         ["shop backup 2026-12-07 143005 (2).tekledger", "shop backup 2026-12-07 143005.tekledger"])

    def test_backup_now_says_where_it_went(self):
        told = []
        with mock.patch.object(self.app, "tell", side_effect=lambda *a, **k: told.append(a)):
            dest = self.app.backup_now()
        self.assertEqual(told[0][0], "Backup saved")
        self.assertIn(dest, told[0][1])

    def test_status_line_shows_where_the_backup_went(self):
        """Found on the PC: the status line kept only the message's first line, "...is saved at:", with no path."""
        dest = self.app.backup_now()
        self.assertIn(dest, self.app.statusbar.cget("text"))
        with mock.patch("tektribe_ledger.gui.filedialog.asksaveasfilename",
                        return_value=os.path.join(self.dir, "stick copy")):
            self.app.backup_dialog()
        self.assertIn(os.path.join(self.dir, "stick copy.tekledger"), self.app.statusbar.cget("text"))

    def test_backup_now_from_the_menu(self):
        fm = self.app.file_menu
        i = next(i for i in range(fm.index("end") + 1)
                 if fm.type(i) == "command" and fm.entrycget(i, "label") == "Back Up Now")
        fm.invoke(i)
        made = os.listdir(os.path.join(self.dir, "Backups"))
        self.assertEqual(len(made), 1)
        self.assertTrue(made[0].endswith(".tekledger"))
        Books.open(os.path.join(self.dir, "Backups", made[0])).close()

    def test_failed_backup_leaves_no_half_file(self):
        with mock.patch("tektribe_ledger.db._check_file", side_effect=BooksError("damaged copy")):
            self.assertIsNone(self.app.backup_now())
        folder = os.path.join(self.dir, "Backups")
        self.assertEqual(os.listdir(folder) if os.path.isdir(folder) else [], [])

    def test_save_a_copy_as_is_always_a_tekledger(self):
        with mock.patch("tektribe_ledger.gui.filedialog.asksaveasfilename",
                        return_value=os.path.join(self.dir, "usb copy")):
            self.app.backup_dialog()
        Books.open(os.path.join(self.dir, "usb copy.tekledger")).close()


def _text(w):
    try:
        return w.cget("text")
    except tk.TclError:
        return ""


def _contrast(a: str, b: str) -> float:
    def lum(h):
        c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


if __name__ == "__main__":
    unittest.main()
