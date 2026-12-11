"""The TekLedger window, offscreen: every page, every form, Settings, About, the File menu and the update check.
Every ledger here is invented sample data (tests/fixtures.py)."""
import os
from unittest import mock

import pytest

pytest.importorskip("PySide6")

from tekledger import URL_GITHUB, URL_OVERSEER, updates  # noqa: E402
from tekledger.settings import Settings  # noqa: E402

from conftest import pump  # noqa: E402

LEDGER_PAGES = ["home", "tabs", "money", "invoices", "bills", "people", "reports"]


def texts(widget) -> list[str]:
    from PySide6.QtWidgets import QAbstractButton, QLabel
    out = []
    for w in [widget] + widget.findChildren(QLabel) + widget.findChildren(QAbstractButton):
        t = getattr(w, "_label", None) or (w.text() if hasattr(w, "text") else "")
        if t:
            out.append(t)
    return out


# ---- start-up ---------------------------------------------------------------------------------------------------
def test_starts_on_welcome_without_a_ledger(make_window):
    win = make_window()
    assert win.current_page == "welcome"
    assert win.windowTitle() == "TekLedger"
    win.navigate("money")                       # ledger pages wait for a ledger
    assert win.current_page == "welcome"
    assert win.strip.ledger.text() == "No ledger open"
    assert win.strip.save.text() == ""


def test_split_title_is_gold_tek_and_ember_ledger(make_window):
    from tekledger.gui.theme import manager
    win = make_window()
    title = win.titlebar.title
    assert title.parts() == ("Tek", "Ledger")
    assert (title.first_role, title.second_role) == ("action", "danger")
    t = manager().theme
    assert (t.action.upper(), t.danger.upper()) == ("#D9A441", "#E5573B")     # TekTribe Ember
    assert "#d9a441" in title.text().lower() and "#e5573b" in title.text().lower()
    win.navigate("about")
    about = win.pages["about"].title
    assert about.parts() == ("Tek", "Ledger") and (about.first_role, about.second_role) == ("action", "danger")


def test_default_theme_is_tektribe_ember(make_window):
    from tekledger.gui.theme import DEFAULT_THEME, manager
    make_window()
    assert DEFAULT_THEME == "tektribe" and manager().theme.label.startswith("TekTribe")


def test_welcome_lists_recent_ledgers_and_opens_one(make_window, ledger):
    win = make_window(recent_ledgers=[ledger])
    page = win.pages["welcome"]
    assert len(page.recent_buttons) == 1
    page.recent_buttons[0].click()
    assert win.books is not None and win.current_page == "home"


def test_reopens_the_ledger_at_start(app, ledger, isolated_config):
    from tekledger.gui.window import TekLedgerWindow
    for on, expect in ((True, ledger), (False, None)):
        win = TekLedgerWindow(Settings(default_ledger=ledger, open_default_on_start=on), interactive=False,
                              startup_checks=False)
        try:
            assert (win.books.path if win.books else None) == expect
        finally:
            win.close()
            win.deleteLater()


def test_the_first_ledger_opened_becomes_the_start_up_one(make_window, ledger):
    win = make_window(ledger)
    assert win.settings.default_ledger == ledger
    assert Settings.load().default_ledger == ledger


# ---- pages -------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("key", LEDGER_PAGES)
def test_every_page_renders_with_data(make_window, ledger, key):
    win = make_window(ledger)
    win.navigate(key)
    pump(0.05)
    page = win.page
    assert win.current_page == key and page.isVisible()
    assert page.title.text()
    assert page.filebar.isVisible()


def test_home_numbers(make_window, ledger):
    win = make_window(ledger)
    shown = texts(win.pages["home"])
    assert win.fmt(sum(t.owed_to_you for t in win.books.tabs())) in shown
    assert win.fmt(win.books.account_balance("till")) in shown
    biggest = max(win.books.tabs(), key=lambda t: t.owed_to_you)
    assert win.pages["home"].top_tabs.ids()[0] == biggest.contact_id


def test_tabs_page_shows_the_selected_tab_and_finds(make_window, ledger):
    win = make_window(ledger)
    tom = win.books.find_contact("Old Tom")
    win.selected_tab = tom
    win.navigate("tabs")
    page = win.page
    assert page.list.current_id() == tom
    assert page.d_name.text() == "Old Tom" and page.d_balance.text() == win.fmt(935)
    assert win.books.find_contact("Green Valley Farm") not in page.list.ids()     # suppliers aren't tabs
    page.search.setText("rosa")
    assert page.list.ids() == [win.books.find_contact("Rosa Méndez")]


def test_home_tab_opens_on_the_tabs_page(make_window, ledger):
    win = make_window(ledger)
    cid = win.pages["home"].top_tabs.ids()[0]
    win.pages["home"].top_tabs.activated.emit(cid)
    assert win.current_page == "tabs" and win.page.list.current_id() == cid


def test_money_filter_and_totals(make_window, ledger):
    win = make_window(ledger)
    win.filters.update(money_from="2026-12-01", money_to="2026-12-01", money_kind="Money out")
    win.navigate("money")
    assert len(win.page.table.ids()) == 1                                  # the rent (the farm bill isn't paid)
    assert "Out of the till $600.00" in win.page.totals.text()


def test_money_date_filter_from_the_page(make_window, ledger):
    win = make_window(ledger)
    win.navigate("money")
    d = win.page.dates
    d.e_from.setText("2026-12-02")
    d.e_to.setText("2026-12-03")
    d.show_btn.click()
    assert {r.date for r in win.money_rows.values()} <= {"2026-12-02", "2026-12-03"}
    assert win.money_rows


def test_reports_switch_and_save_csv(make_window, ledger, tmp_path):
    from tekledger import reports
    win = make_window(ledger)
    win.navigate("reports")
    for name in reports.REPORTS:
        win.page.which.setCurrentText(name)
        pump(0.02)
        assert win.report is not None and win.page.table.isVisible(), name
    p = win.save_report_csv(str(tmp_path / "r.csv"))
    assert os.path.getsize(p) > 0


def test_people_page_lists_everyone(make_window, ledger):
    win = make_window(ledger)
    win.navigate("people")
    assert len(win.page.table.ids()) == 6


# ---- forms -----------------------------------------------------------------------------------------------------
def test_money_in_with_a_new_person(make_window, ledger):
    from tekledger.gui.forms import MoneyForm
    win = make_window(ledger)
    f = MoneyForm(win, "in")
    assert win.forms == [f] and f.isVisible()
    f.e_amount.setText("12.345")
    assert not f.ok() and "2 decimal" in f.error.text()
    f.e_amount.setText("12.34")
    f.c_who.setCurrentText("New Neighbour")
    f.e_note.setText("jam")
    assert f.ok() and win.forms == []
    r = [r for r in win.books.money_rows() if r.note == "jam"][0]
    assert (r.amount, r.contact_name, r.what) == (1234, "New Neighbour", "Sales")


def test_change_and_delete_money(make_window, ledger):
    win = make_window(ledger)
    win.filters.update(money_from="0001-01-01", money_to="9999-12-31")
    win.navigate("money")
    rid = next(r.tx_id for r in win.money_rows.values() if r.note == "Community jar")
    win.page.table.select(rid)
    assert win.sel["money"] == rid
    f = win.edit_money()
    f.e_amount.setText("30")
    assert f.ok()
    assert next(r for r in win.books.money_rows() if r.note == "Community jar").amount == 3000
    win.page.table.select(rid)
    win.delete_money()
    assert all(r.note != "Community jar" for r in win.books.money_rows())


def test_add_to_tab_then_pay(make_window, ledger):
    from tekledger.gui.forms import TabChargeForm
    win = make_window(ledger)
    f = TabChargeForm(win)
    f.c_who.setCurrentText("Fresh Face")
    f.e_what.setText("Apples")
    f.e_amount.setText("3.50")
    assert f.ok()
    cid = win.books.find_contact("Fresh Face")
    win.selected_tab = cid
    win.navigate("tabs")
    p = win.pay_selected_tab()
    assert p.e_amount.text() == "3.50"
    p.e_amount.setText("2")
    assert p.ok()
    assert win.books.account_balance("owed_to_you", contact_id=cid) == 150


def test_tab_csv(make_window, ledger, tmp_path):
    win = make_window(ledger)
    win.selected_tab = win.books.find_contact("Old Tom")
    with open(win.save_tab_csv(str(tmp_path / "tom.csv")), encoding="utf-8-sig") as fh:
        assert "9.35" in fh.read()


def test_invoice_live_totals_save_and_pdf(make_window, ledger, tmp_path):
    from tekledger.gui.forms import InvoiceForm
    win = make_window(ledger)
    f = InvoiceForm(win)
    f.c_who.setCurrentText("Lin's Bakery")
    f.e_tax.setText("10")
    f.lines[0].desc.setText("Honey")
    f.lines[0].qty.setText("1.5")
    f.lines[0].price.setText("12.99")
    f.add_line().desc.setText("Eggs")
    f.lines[1].price.setText("4.00")
    assert "Total $25.84" in f.totals.text()                              # 19.49 + 4.00, plus 2.35 tax
    pdf = str(tmp_path / "out.pdf")
    f.save_and_pdf(pdf)
    assert f.pdf_path == pdf
    with open(pdf, "rb") as fh:
        assert fh.read(5) == b"%PDF-"
    inv = win.books.invoice(f.saved_id)
    assert (inv.subtotal, inv.tax, inv.total, inv.contact_name) == (2349, 235, 2584, "Lin's Bakery")


def test_invoice_no_fee_note_button(make_window, ledger):
    from tekledger.gui.forms import InvoiceForm
    from tekledger.settings import SUGGESTED_PAYMENT_NOTE
    win = make_window(ledger)
    f = InvoiceForm(win)
    f.fee_btn.click()
    assert f.e_note.text() == SUGGESTED_PAYMENT_NOTE
    f.cancel()


def test_invoice_form_stays_open_on_a_mistake(make_window, ledger):
    from tekledger.gui.forms import InvoiceForm
    win = make_window(ledger)
    f = InvoiceForm(win)
    f.c_who.setCurrentText("Someone")
    f.lines[0].desc.setText("Thing")
    f.lines[0].price.setText("abc")
    assert not f.ok()
    assert "Line 1" in f.error.text() and f.isVisible() and win.forms == [f]
    f.cancel()


def test_invoice_actions_from_the_page(make_window, ledger, tmp_path):
    win = make_window(ledger)
    win.navigate("invoices")
    inv = [i for i in win.books.invoices() if i.balance > 0][0]
    win.page.table.select(inv.id)
    assert win.sel["invoices"] == inv.id
    win.mark_invoice_paid()
    assert win.books.invoice(inv.id).status == "paid"
    win.mark_invoice_unpaid()
    assert win.books.invoice(inv.id).paid == 0
    p = win.pay_invoice()
    p.e_amount.setText("10")
    assert p.ok() and win.books.invoice(inv.id).paid == 1000
    assert win.invoice_to_pdf(inv.id, str(tmp_path / "i.pdf"))
    f = win.open_invoice()
    assert f.e_number.text() == inv.number
    f.cancel()
    win.delete_invoice()
    assert inv.id not in [i.id for i in win.books.invoices()]


def test_bill_and_contact_forms(make_window, ledger):
    from tekledger.gui.forms import BillForm, ContactForm
    win = make_window(ledger)
    f = BillForm(win)
    f.c_who.setCurrentText("Water Co")
    f.e_amount.setText("45.00")
    f.e_what.setText("Water")
    assert f.ok()
    b = [b for b in win.books.bills() if b.contact_name == "Water Co"][0]
    assert b.amount == 4500
    win.navigate("bills")
    win.page.table.select(b.id)
    p = win.pay_bill()
    assert p.ok() and win.books.bill(b.id).balance == 0
    c = ContactForm(win, win.books.contact(b.contact_id))
    c.e_phone.setText("555-0000")
    assert c.ok()
    assert win.books.contact(b.contact_id).phone == "555-0000"
    win.navigate("people")
    win.page.table.select(b.contact_id)
    f = win.edit_person()
    assert f.e_name.text() == "Water Co"
    f.cancel()


def test_import_form(make_window, ledger, tmp_path):
    win = make_window(ledger)
    p = tmp_path / "people.csv"
    p.write_text("Display Name,Phone\nImported One,1\nImported Two,2\n", encoding="utf-8")
    f = win.import_dialog("contacts", str(p))
    assert f.mapping()["name"] == 0
    assert f.ok()
    assert win.books.find_contact("Imported Two") is not None


def test_starting_cash_and_categories(make_window, ledger):
    from tekledger.gui.forms import CategoriesForm, StartingCashForm
    win = make_window(ledger)
    f = StartingCashForm(win)
    f.e_amount.setText("2000")
    assert f.ok()
    assert win.books.starting_cash()[1] == 200000
    c = CategoriesForm(win)
    c.e_name.setText("Honey")
    c.add("in")
    assert "Honey" in [r["name"] for r in win.books.categories("in")]
    c.cancel()


def test_escape_cancels_a_form(make_window, ledger):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from tekledger.gui.forms import MoneyForm
    win = make_window(ledger)
    f = MoneyForm(win, "in")
    QTest.keyClick(f, Qt.Key_Escape)
    assert f.done and win.forms == []


def test_settings_wait_while_a_form_is_open(make_window, ledger):
    from tekledger.gui.forms import MoneyForm
    win = make_window(ledger)
    f = MoneyForm(win, "in")
    win.open_settings()
    assert not win.settings_panel.isVisible() and "Close the open form" in status_text(win)
    f.cancel()
    win.open_settings()
    assert win.settings_panel.isVisible()


# ---- Settings, About, updates --------------------------------------------------------------------------------------
def test_settings_save_at_once_and_persist(make_window, ledger):
    win = make_window(ledger)
    win.open_settings("shop")
    pump(0.05)
    page = win.settings_panel.pages["shop"].widget()
    from PySide6.QtWidgets import QLineEdit
    name = next(e for e in page.findChildren(QLineEdit) if e.accessibleName() == "Shop name")
    name.setText("Market Co-op")
    name.editingFinished.emit()
    win.open_settings("money")
    pump(0.05)
    page = win.settings_panel.pages["money"].widget()
    cur = next(e for e in page.findChildren(QLineEdit) if e.accessibleName() == "Currency symbol")
    cur.setText("€")
    cur.editingFinished.emit()
    s = Settings.load()
    assert (s.shop_name, s.currency) == ("Market Co-op", "€")
    assert not s.check_updates_on_start                                   # stays off unless switched on
    assert win.fmt(100).startswith("€")
    cur.setText("")
    cur.editingFinished.emit()
    assert cur.error_label.isVisible() and Settings.load().currency == "€"   # a bad value is refused


def test_every_settings_section_opens(make_window, ledger):
    win = make_window(ledger)
    for key in ("shop", "money", "ledger", "appearance", "updates"):
        win.open_settings(key)
        pump(0.03)
        assert win.settings_panel.pages[key].isVisible(), key


def test_ledger_settings_use_the_open_one_and_clear_recent(make_window, ledger, tmp_path):
    win = make_window(ledger)
    assert win.new_books(str(tmp_path / "second"))
    win.use_open_ledger_at_start()
    assert Settings.load().default_ledger == str(tmp_path / "second.tekledger")
    win.clear_recent()
    assert Settings.load().recent_ledgers == []


def test_a_look_change_rebuilds_and_keeps_everything(make_window, ledger):
    win = make_window(ledger)
    win.navigate("money")
    win.set_appearance(theme="forest", font_size=12)
    pump(0.05)
    assert win.current_page == "money" and win.books is not None
    assert win.page.table.ids()


def test_about_links_and_details(make_window, ledger):
    win = make_window(ledger)
    win.navigate("about")
    about = win.pages["about"]
    opened = []
    with mock.patch.object(win, "open_link", side_effect=opened.append):
        about.gh.click()
        about.ov.click()
    assert opened == [URL_GITHUB, URL_OVERSEER]
    assert "Napistu69/TekTribe-Ledger" in " ".join(texts(about))
    assert "Formerly TekTribe Ledger" in " ".join(texts(about))
    assert ledger in about.info["ledger"].text().replace("\u200b", "")
    win.copy_about_details()
    from PySide6.QtGui import QGuiApplication
    assert "TekLedger 0.3.0" in QGuiApplication.clipboard().text()


def test_update_check_is_off_at_start(app, ledger, isolated_config):
    from tekledger.gui.window import TekLedgerWindow
    with mock.patch.object(updates, "check_latest") as check:
        win = TekLedgerWindow(Settings(), interactive=False, autoload=False)
        pump(0.05)
        win._update_done.disconnect()
        win.close()
        win.deleteLater()
    assert not check.called


def test_update_check_on_request(make_window):
    win = make_window()
    res = updates.UpdateResult("newer", "TekLedger 0.4.0 is out.", "0.3.0", "0.4.0")
    with mock.patch.object(updates, "check_latest", return_value=res) as check:
        win.check_updates(manual=True)
        assert win.wait_idle()
        pump(0.05)
    assert check.called and win.update_status == res.message
    assert win.toast is not None


def test_export_everything_and_switch_ledgers(make_window, ledger, tmp_path):
    win = make_window(ledger)
    files = win.export_everything(str(tmp_path))
    assert len(files) == 9
    other = str(tmp_path / "second.tekledger")
    assert win.new_books(other[:-len(".tekledger")])
    assert win.books.path == other and win.books.counts()["contacts"] == 0
    assert win.open_books(ledger)
    assert win.settings.recent_ledgers[:2] == [os.path.abspath(ledger), os.path.abspath(other)]
    bad = tmp_path / "x.tekledger"
    bad.write_text("not books")
    assert not win.open_books(str(bad))
    assert win.books.path == ledger                                     # still on the good file


def test_file_menu_opens_from_the_bar(make_window, ledger):
    win = make_window(ledger)
    menu = win.popup_menu("file", win.page.filebar.file_btn)
    pump(0.02)
    assert menu.isVisible()
    menu.close()


def status_text(win) -> str:
    """The status line as plain text (it shows paths with invisible break points so they can wrap)."""
    return win.strip.status.text().replace("\u200b", "")
