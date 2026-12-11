"""What 0.2.0 promised, kept in 0.3.0 (TekLedger): .tekledger as the only file type, settings moved without
touching the old ones, New/Open, the Saved indicator and Back Up Now. Every ledger here is invented sample data."""
import ast
import datetime as dt
import hashlib
import importlib.util
import json
import os
import re
import shutil
import sqlite3
from pathlib import Path
from unittest import mock

import pytest

import fixtures
import tekledger
from tekledger import APP_FORMER_NAME, APP_NAME, LEDGER_EXT, URL_GITHUB, URL_OVERSEER, config, is_ledger_path
from tekledger.db import APPLICATION_ID, Books, BooksError
from tekledger.savestate import NO_LEDGER, PENDING, SAVED, SAVING, SaveState
from tekledger.settings import Settings

from conftest import pump

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "tekledger"
MADE_BY_010 = Path(__file__).resolve().parent / "data" / "made-by-0.1.0.tektomes"   # a real file from 0.1.0
OLD_NAME = re.compile(r"(?i)tomes|\btome\b")      # not "customer"
OLD_PRODUCT = re.compile(r"TekTribe ?Ledger")
# The only places old names may appear as program strings: finding (never changing) old settings and folders.
ALLOWED_OLD = {("config.py", "Tomes"), ("config.py", "default_tomes"), ("config.py", "recent_tomes")}
ALLOWED_OLD_PRODUCT = {("__init__.py", "TekTribe Ledger"), ("config.py", "TekTribe Ledger")}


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


def program_strings(pattern):
    """Every string the app could show (docstrings and comments aside), as (file, line, text)."""
    found = []
    for f in sorted(PKG.rglob("*.py")):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        docs = {id(n.body[0].value) for n in ast.walk(tree)
                if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef)) and n.body
                and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
        for n in ast.walk(tree):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs and pattern.search(n.value):
                found.append((f.name, n.lineno, n.value))
    return found


# ---- the name -------------------------------------------------------------------------------------------------
def test_product_name_links_and_package():
    assert APP_NAME == "TekLedger"
    assert APP_FORMER_NAME == "TekTribe Ledger"
    assert tekledger.APP_VERSION == "0.3.0"
    assert URL_GITHUB == "https://github.com/Napistu69/TekTribe-Ledger"    # the repo keeps its name: old links work
    assert URL_OVERSEER == "https://overseer.ae"
    for old in ("tektribe_tomes", "tektribe_ledger"):
        assert importlib.util.find_spec(old) is None
        assert not (ROOT / old).exists()
    assert not (ROOT / "tektribe_ledger.spec").exists()


def test_no_string_in_the_app_says_tomes():
    assert [f for f in program_strings(OLD_NAME) if (f[0], f[2]) not in ALLOWED_OLD] == []


def test_no_string_in_the_app_uses_the_old_product_name():
    assert [f for f in program_strings(OLD_PRODUCT) if (f[0], f[2]) not in ALLOWED_OLD_PRODUCT] == []


def test_readme_and_notice_use_the_new_name():
    for name in ("README.md", "NOTICE"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert "TekLedger" in text
        assert "TekTribe Ledger" in text, f"{name} should say what TekLedger used to be called"
        assert [l for l in text.splitlines() if OLD_NAME.search(l) and "TekTribe Tomes" not in l] == [], name


def test_changelog_keeps_the_dated_020_entry_and_has_030():
    log = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "## 0.2.0 - 2026-12-07" in log
    assert "## [0.3.0] - Unreleased" in log
    assert log.index("[0.3.0]") < log.index("0.2.0")


# ---- .tekledger only -------------------------------------------------------------------------------------------
def test_only_tekledger_counts_as_a_ledger():
    assert LEDGER_EXT == ".tekledger"
    for p in ("shop.tekledger", r"C:\Users\x\My Shop.TEKLEDGER"):
        assert is_ledger_path(p), p
    for p in ("shop.tektomes", "shop.TEKTOMES", "shop.tekledger.tektomes", "shop.db", "shop"):
        assert not is_ledger_path(p), p
    assert not hasattr(tekledger, "LEGACY_EXT")


def test_new_files_carry_the_ledger_marker(tmp_path):
    b = Books.create(str(tmp_path / "new.tekledger"))
    assert b.application_id == APPLICATION_ID == 0x54544C47                   # "TTLG", same as 0.2.0
    b.close()
    Books.open(str(tmp_path / "new.tekledger")).close()


def test_a_tektomes_file_is_refused_and_left_alone(tmp_path):
    assert MADE_BY_010.is_file()
    p = tmp_path / "old.tektomes"
    shutil.copy2(MADE_BY_010, p)
    before = sha(p)
    with pytest.raises(BooksError, match=r"\.tekledger"):
        Books.open(str(p))
    assert sha(p) == before
    with pytest.raises(BooksError):
        Books.create(str(tmp_path / "fresh.tektomes"))
    assert not (tmp_path / "fresh.tektomes").exists()


def test_old_marker_is_refused_even_when_renamed(tmp_path):
    tmp_path = tmp_path / "here"
    tmp_path.mkdir()
    p = tmp_path / "renamed.tekledger"
    shutil.copy2(MADE_BY_010, p)
    before = sha(p)
    with pytest.raises(BooksError, match="not a TekLedger file"):
        Books.open(str(p))
    assert sha(p) == before
    assert sorted(os.listdir(tmp_path)) == ["renamed.tekledger"]           # no journal or temp left


def test_a_ledger_made_by_020_opens_unchanged(tmp_path):
    """0.3.0 changes only the screens: a file 0.2.0 made (same marker, same tables) opens as it is."""
    b = fixtures.tmp_books(str(tmp_path))
    path = b.path
    b.close()
    before = sha(path)
    with Books.open(path) as b:
        assert b.unbalanced() == []
    assert sha(path) == before


# ---- settings moved: old ones read once, never changed -------------------------------------------------------
@pytest.fixture
def cfg_env(tmp_path, monkeypatch):
    new = tmp_path / "TekLedger" / "config.json"
    old = tmp_path / "Ledger" / "config.json"
    monkeypatch.setenv("TEKLEDGER_CONFIG", str(new))
    monkeypatch.setenv("TEKLEDGER_LEGACY_CONFIG", str(old))
    return new, old


def test_folder_is_tekledger_and_the_old_ones_are_found(tmp_path, monkeypatch):
    monkeypatch.delenv("TEKLEDGER_CONFIG")
    monkeypatch.delenv("TEKLEDGER_LEGACY_CONFIG")
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    assert Path(config.config_path()).parts[-4:] == ("Roaming", "TekTribe", "TekLedger", "config.json")
    assert [Path(p).parts[-3:] for p in config.legacy_config_paths()] == [
        ("TekTribe", "Ledger", "config.json"), ("TekTribe", "Tomes", "config.json")]


def test_020_settings_seed_once_and_the_old_file_is_untouched(cfg_env):
    new, old = cfg_env
    old.parent.mkdir(parents=True)
    old.write_text(json.dumps({"shop_name": "Corner Market", "currency": "€", "font_size": 14, "theme": "emerald",
                               "default_ledger": r"C:\shop\Corner Market.tekledger",
                               "recent_ledgers": [r"C:\shop\Corner Market.tekledger", r"C:\shop\old.tektomes"]}),
                   encoding="utf-8")
    before = sha(old)
    s = Settings.load()
    assert (s.shop_name, s.currency) == ("Corner Market", "€")
    assert s.default_ledger == r"C:\shop\Corner Market.tekledger"
    assert s.recent_ledgers == [r"C:\shop\Corner Market.tekledger"]          # a .tektomes is never listed
    assert new.is_file() and sha(old) == before
    s.shop_name = "Changed"
    s.save()
    assert Settings.load().shop_name == "Changed"                           # the new file wins from now on
    assert sha(old) == before


def test_010_settings_keys_are_renamed_and_tektomes_dropped(cfg_env):
    new, old = cfg_env
    old.parent.mkdir(parents=True)
    old.write_text(json.dumps({"shop_name": "Old Shop", "default_tomes": r"C:\shop\Old.tektomes",
                               "recent_tomes": [r"C:\shop\Old.tektomes", r"C:\shop\new.tekledger"]}), encoding="utf-8")
    s = Settings.load()
    assert s.shop_name == "Old Shop" and s.default_ledger == ""
    assert s.recent_ledgers == [r"C:\shop\new.tekledger"]


def test_empty_legacy_override_means_no_old_settings(monkeypatch, tmp_path):
    monkeypatch.setenv("TEKLEDGER_LEGACY_CONFIG", "")
    assert config.legacy_config_paths() == []
    monkeypatch.delenv("TEKLEDGER_LEGACY_CONFIG")
    monkeypatch.setenv("TEKLEDGER_CONFIG", str(tmp_path / "c.json"))
    assert config.legacy_config_paths() == []                             # a test config never reads real old ones


def test_the_look_is_handed_over_once(cfg_env, tmp_path):
    from tekledger.gui.app import hand_over_legacy_look
    new, old = cfg_env
    old.parent.mkdir(parents=True)
    old.write_text(json.dumps({"font_size": 16, "ui_scale": 150, "theme": "emerald", "shop_name": "X"}), encoding="utf-8")
    folder = tmp_path / "look"
    folder.mkdir()
    assert hand_over_legacy_look(str(folder))
    data = json.loads((folder / "appearance.json").read_text(encoding="utf-8"))
    assert (data["font_size"], data["ui_scale"]) == (16, 150)
    assert data["theme"] == "tektribe"                                   # the theme starts on TekTribe Ember
    assert not hand_over_legacy_look(str(folder))                         # only the first time


# ---- the save model ----------------------------------------------------------------------------------------------
def test_save_states():
    s = SaveState()
    assert (s.state, s.text()) == (NO_LEDGER, "")
    s.ledger_opened()
    assert s.state == SAVED and s.text().startswith("All changes saved")
    s.write_event("begin")
    assert (s.state, s.text()) == (SAVING, "Saving\u2026")
    s.write_event("commit", dt.datetime(2026, 12, 7, 14, 30))
    assert s.text() == "Saved \u2713"
    s.settle()
    assert s.text() == "All changes saved \u2713 \u00b7 last change 14:30"


def test_an_open_changed_form_is_never_called_saved():
    s = SaveState()
    s.ledger_opened()
    form = object()
    s.form_changed(form, True)
    assert s.state == PENDING and not s.is_saved and "Not saved yet" in s.text()
    s.write_event("begin")
    s.write_event("rollback")
    assert s.state == PENDING
    s.form_changed(form, False)
    assert s.state == SAVED


# ---- the window: New, Open, Saved, Back Up -----------------------------------------------------------------------
def indicator(win) -> str:
    return win.strip.save.text()


def test_file_menu_items_and_shortcuts(make_window, ledger):
    win = make_window(ledger)
    items = {}
    for it in win.file_menu_items():
        if isinstance(it, tuple):
            items[it[0]] = it[1]
    assert items["New Ledger\u2026"] == "Ctrl+N" and items["Open Ledger\u2026"] == "Ctrl+O"
    assert "Back Up Now" in items and "Save a Copy As\u2026" in items and "Export Everything to CSV\u2026" in items
    labels = list(items)
    assert labels.index("Open Ledger\u2026") < labels.index("Back Up Now") < labels.index("Export Everything to CSV\u2026")
    menu = win.build_menu()
    texts = [a.text() for a in menu.actions()]
    assert "Recent Ledgers" in texts
    recent = next(a for a in menu.actions() if a.text() == "Recent Ledgers").menu()
    assert any(ledger in a.text() for a in recent.actions())
    assert set(win.shortcuts) >= {"Ctrl+N", "Ctrl+O", "Ctrl+S", "Ctrl+Shift+S", "F1"}


def test_open_picker_offers_only_tekledger():
    from tekledger.gui import window
    assert "*.tekledger" in window.OPEN_FILTER and "tektomes" not in window.OPEN_FILTER


def test_ctrl_n_makes_a_new_tekledger(make_window, ledger, tmp_path):
    win = make_window(ledger)
    target = str(tmp_path / "Second shop")
    with mock.patch.object(win, "_ask_new_ledger", return_value=target) as ask:
        win.shortcuts["Ctrl+N"].activated.emit()
    assert ask.called
    assert win.books.path == os.path.abspath(target + ".tekledger")
    assert win.books.application_id == APPLICATION_ID
    assert "Second shop.tekledger" in win.windowTitle()
    assert win.settings.recent_ledgers[0] == os.path.abspath(target + ".tekledger")
    assert indicator(win).startswith("All changes saved")


def test_new_refuses_an_existing_file(make_window, ledger):
    win = make_window(ledger)
    told = []
    with mock.patch.object(win, "_ask_new_ledger", return_value=ledger), \
            mock.patch.object(win, "tell", side_effect=lambda *a, **k: told.append(a)):
        win.new_books_dialog()
    assert os.path.abspath(win.books.path) == os.path.abspath(ledger)
    assert told[0][0] == "That file already exists"


def test_ctrl_o_opens_a_tekledger_and_never_changes_it(make_window, ledger, tmp_path):
    win = make_window(ledger)
    other = fixtures.tmp_books(str(tmp_path), "other.tekledger")
    other_path = other.path
    other.close()
    before = sha(other_path)
    with mock.patch.object(win, "_ask_open_ledger", return_value=other_path) as ask:
        win.shortcuts["Ctrl+O"].activated.emit()
    assert ask.called
    assert os.path.abspath(win.books.path) == os.path.abspath(other_path)
    assert "other.tekledger" in win.windowTitle()
    win.books.close()
    win.books = None
    assert sha(other_path) == before


def test_a_tektomes_is_not_opened_by_the_app(make_window, ledger, tmp_path):
    win = make_window(ledger)
    p = tmp_path / "old.tektomes"
    shutil.copy2(MADE_BY_010, p)
    before = sha(p)
    assert not win.open_books(str(p))
    assert os.path.abspath(win.books.path) == os.path.abspath(ledger)
    assert sha(p) == before


def test_a_tektomes_on_the_command_line_is_ignored():
    from tekledger.gui import app as app_mod
    with mock.patch("tekledger.gui.window.TekLedgerWindow") as cls, \
            mock.patch("PySide6.QtWidgets.QApplication.exec", return_value=0), \
            mock.patch("tekledger.gui.app.hand_over_legacy_look"), mock.patch("tekledger.gui.theme.manager.install"):
        cls.return_value.settings.window_zoomed = False
        app_mod.main(["TekLedger.exe", r"C:\shop\old.tektomes"])
    assert cls.call_args.kwargs["books_path"] is None


def test_indicator_follows_a_real_write(make_window, ledger):
    win = make_window(ledger)
    seen = []
    original = win._on_write

    def spy(event):
        original(event)
        seen.append((event, indicator(win)))
    win.books.on_write = spy
    assert indicator(win).startswith("All changes saved")
    cat = win.books.find_or_add_category("Sales", "in")
    win.books.record_money("in", "2026-12-07", 1234, cat, note="test")
    assert seen[0] == ("begin", "Saving\u2026")
    assert seen[-1] == ("commit", "Saved \u2713")
    win._settle()
    assert indicator(win).startswith("All changes saved \u2713 \u00b7 last change")


def test_saved_flashes_then_settles_by_itself(make_window, ledger):
    win = make_window(ledger)
    win._settle_timer.setInterval(50)
    cat = win.books.find_or_add_category("Sales", "in")
    win.books.record_money("in", "2026-12-07", 100, cat)
    assert indicator(win) == "Saved \u2713"
    pump(0.3)
    assert indicator(win).startswith("All changes saved")


def test_failed_write_changes_nothing_and_never_shows_saving(make_window, ledger):
    win = make_window(ledger)
    before = rows(ledger)
    with pytest.raises(Exception):
        win.books.record_money("in", "2026-12-07", 1234, 999999, note="no such category")
    assert indicator(win) != "Saving\u2026"
    assert win.save_state.state == SAVED
    assert rows(ledger) == before


def test_unsaved_form_shows_not_saved_until_saved(make_window, ledger):
    from tekledger.gui.forms import MoneyForm
    win = make_window(ledger)
    f = MoneyForm(win, "in")
    pump(0.05)
    assert indicator(win).startswith("All changes saved")                 # opened, nothing typed yet
    f.e_amount.setText("12.")
    assert "Not saved yet" in indicator(win)
    before = rows(ledger)
    f.e_amount.setText("12.50")
    assert f.ok() and f.done
    assert "Not saved yet" not in indicator(win)
    assert rows(ledger) != before                                         # it really went into the file
    win._settle()
    assert indicator(win).startswith("All changes saved")


def test_saving_through_a_form_reads_saving_then_saved(make_window, ledger):
    from tekledger.gui.forms import InvoiceForm, MoneyForm
    win = make_window(ledger)
    seen = []
    original = win._on_write

    def spy(event):
        original(event)
        seen.append((event, indicator(win)))
    win.books.on_write = spy
    f = MoneyForm(win, "in")
    f.e_amount.setText("12.50")
    assert win.save_state.state == PENDING
    assert f.ok()
    assert seen == [("begin", "Saving\u2026"), ("commit", "Saved \u2713")]
    seen.clear()
    f = InvoiceForm(win)                     # a new customer: two writes (the person, then the invoice)
    f.c_who.setCurrentText("Brand New Customer")
    f.lines[0].desc.setText("Honey")
    f.lines[0].price.setText("12.99")
    assert f.ok()
    assert [e for e, _ in seen] == ["begin", "commit", "begin", "commit"]
    assert all(text in ("Saving\u2026", "Saved \u2713") for _, text in seen), seen


def test_a_form_whose_save_fails_stays_open_and_not_saved(make_window, ledger):
    from tekledger.gui.forms import MoneyForm
    win = make_window(ledger)
    f = MoneyForm(win, "in")
    f.e_amount.setText("abc")
    assert not f.ok()
    assert not f.done and f.error.isVisible() and f.error.text()
    assert "Not saved yet" in indicator(win)
    f.cancel()
    assert indicator(win).startswith("All changes saved")


def test_invoice_lines_and_notes_count_as_changes(make_window, ledger):
    from tekledger.gui.forms import InvoiceForm
    win = make_window(ledger)
    f = InvoiceForm(win)
    assert win.save_state.state == SAVED
    f.add_line()
    assert win.save_state.state == PENDING
    f.cancel()
    f = InvoiceForm(win)
    f.lines[-1].desc.setText("Honey")
    assert win.save_state.state == PENDING
    f.cancel()
    f = InvoiceForm(win)
    f.t_notes.insertPlainText("deliver Friday")
    assert win.save_state.state == PENDING
    f.cancel()
    assert win.save_state.state == SAVED


def test_settings_and_about_never_mark_the_ledger_unsaved(make_window, ledger):
    win = make_window(ledger)
    win.open_settings("shop")
    pump(0.05)
    win.update_setting(shop_name="Another name")
    assert win.save_state.state == SAVED
    win.settings_panel.close_panel()
    win.navigate("about")
    assert win.save_state.state == SAVED


def test_import_waiting_is_not_saved(make_window, ledger, tmp_path):
    win = make_window(ledger)
    csv = tmp_path / "people.csv"
    csv.write_text("Name,Phone\nNew Person,555-0100\n", encoding="utf-8")
    f = win.import_dialog("contacts", str(csv))
    assert win.save_state.state == PENDING
    f.cancel()
    assert win.save_state.state == SAVED


def test_ctrl_s_tells_the_truth(make_window, ledger):
    from tekledger.gui.forms import MoneyForm
    win = make_window(ledger)
    win.save_shortcut()
    assert "Everything is saved" in status_text(win)
    f = MoneyForm(win, "in")
    f.e_note.setText("half")
    win.save_shortcut()
    assert "still open" in status_text(win)
    f.cancel()


def test_shortcuts_wait_while_a_form_is_open(make_window, ledger):
    from tekledger.gui.forms import MoneyForm
    win = make_window(ledger)
    f = MoneyForm(win, "in")
    with mock.patch.object(win, "_ask_new_ledger", return_value="") as ask:
        win.shortcuts["Ctrl+N"].activated.emit()
    assert not ask.called
    f.cancel()


def test_closing_with_an_unsaved_form_asks_first(make_window, ledger):
    from tekledger.gui.forms import MoneyForm
    win = make_window(ledger)
    win.interactive = True
    f = MoneyForm(win, "in")
    f.e_note.setText("half")
    win.close()
    pump(0.05)
    assert win.isVisible() and win.books is not None                       # still open
    assert win.message is not None                                          # it asks first
    win.hide_message()
    win.interactive = False
    f.cancel()


def test_indicator_is_readable_in_every_theme(app):
    from tekledger.gui.theme import THEMES
    for name, t in THEMES.items():
        for fg in (t.ok, t.warn, t.text_dim):
            assert _contrast(fg, t.base) >= 3.0, (name, fg)


# ---- Back Up Now ------------------------------------------------------------------------------------------------
def test_backup_now_writes_an_openable_timestamped_copy(make_window, ledger):
    win = make_window(ledger)
    before = sha(ledger)
    when = dt.datetime(2026, 12, 7, 14, 30, 5)
    dest = win.backup_now(when)
    assert os.path.basename(dest) == "shop backup 2026-12-07 143005.tekledger"
    assert os.path.dirname(dest) == os.path.join(os.path.dirname(ledger), "Backups")
    assert sha(ledger) == before
    assert rows(dest) == rows(ledger)
    with Books.open(dest) as b:
        assert b.application_id == APPLICATION_ID and b.unbalanced() == []
    again = win.backup_now(when)                                          # same second: never overwrites
    assert again.endswith("143005 (2).tekledger")


def test_backup_now_says_where_it_went(make_window, ledger):
    win = make_window(ledger)
    told = []
    with mock.patch.object(win, "tell", side_effect=lambda *a, **k: told.append(a)):
        dest = win.backup_now()
    assert told[0][0] == "Backup saved" and dest in told[0][1]
    dest = win.backup_now()
    assert dest in status_text(win)


def test_backup_now_from_the_bar_and_the_menu(make_window, ledger):
    win = make_window(ledger)
    win.navigate("home")
    bar = win.page.filebar
    bar.backup_btn.click()
    menu = win.build_menu()
    next(a for a in menu.actions() if a.text().startswith("Back Up Now")).trigger()
    made = os.listdir(os.path.join(os.path.dirname(ledger), "Backups"))
    assert len(made) == 2 and all(m.endswith(".tekledger") for m in made)


def test_failed_backup_leaves_no_half_file(make_window, ledger):
    win = make_window(ledger)
    with mock.patch("tekledger.db._check_file", side_effect=BooksError("damaged copy")):
        assert win.backup_now() is None
    folder = os.path.join(os.path.dirname(ledger), "Backups")
    assert (os.listdir(folder) if os.path.isdir(folder) else []) == []


def test_save_a_copy_as_is_always_a_tekledger(make_window, ledger, tmp_path):
    win = make_window(ledger)
    with mock.patch.object(win, "_ask_save", return_value=str(tmp_path / "usb copy")):
        win.shortcuts["Ctrl+Shift+S"].activated.emit()
    Books.open(str(tmp_path / "usb copy.tekledger")).close()
    assert str(tmp_path / "usb copy.tekledger") in status_text(win)


def _contrast(a: str, b: str) -> float:
    def lum(h):
        c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def status_text(win) -> str:
    """The status line as plain text (it shows paths with invisible break points so they can wrap)."""
    return win.strip.status.text().replace("\u200b", "")
