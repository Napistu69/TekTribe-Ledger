"""TekLedger's own settings sections (the Appearance section comes from the glass kit). Changes save at once."""
from __future__ import annotations

from PySide6.QtWidgets import QVBoxLayout, QWidget

from .. import money
from ..pdf import PAPER
from ..settings import SUGGESTED_PAYMENT_NOTE
from .parts import breakable, flow_box, plain, text_box
from .theme.settings_kit import APPEARANCE, Section, SettingRow, combo, field, section
from .theme.widgets import ToggleSwitch, button, label


def _button(text: str, cb, variant=None):
    b = button(text, variant)
    b.keep_full_text = True
    b.clicked.connect(lambda _=False: cb())
    return b


def sections(win) -> list[Section]:
    s = win.settings

    def text_field(attr: str, name: str, check=None):
        e = field(getattr(s, attr))
        e.setAccessibleName(name)
        err = label("", "caption", wrap=True)
        err.hide()

        def done():
            value = e.text().strip()
            problem = check(value) if check else ""
            err.setText(problem or "")
            err.setVisible(bool(problem))
            if not problem and value != getattr(win.settings, attr):
                win.update_setting(**{attr: value})
        e.editingFinished.connect(done)
        e.error_label = err
        return e

    def shop():
        address = text_box(s.shop_address, 3)
        address.setAccessibleName("Shop address")
        address.textChanged.connect(lambda: win.update_setting(shop_address=plain(address)))
        logo = label(breakable(s.logo_path) or "No logo", "caption", wrap=True)
        logo_btns, f = flow_box()
        f.addWidget(_button("Choose…", win.choose_logo))
        f.addWidget(_button("Clear", lambda: win.update_setting(logo_path="", rebuild=True), "flat"))
        note = text_field("payment_note", "Payment note")
        fee = _button("Use no-fee note", lambda: (note.setText(SUGGESTED_PAYMENT_NOTE),
                                                  win.update_setting(payment_note=SUGGESTED_PAYMENT_NOTE)))
        return section("Your shop", [
            SettingRow("Shop name", "Printed at the top of every invoice.", text_field("shop_name", "Shop name")),
            SettingRow("Address", "", address),
            SettingRow("Phone", "", text_field("shop_phone", "Phone")),
            SettingRow("Email", "", text_field("shop_email", "Email")),
            SettingRow("Extra line", "Tax number, website…", text_field("shop_extra", "Extra line")),
            SettingRow("Thank-you line", "At the bottom of each invoice.", text_field("invoice_footer", "Thank-you line")),
            SettingRow("Logo (PNG or JPG)", "Optional. Shown on invoices.", logo_btns), logo,
            SettingRow("Payment note", "Shown on new invoices, for example that there are no card fees.", note),
            SettingRow("No card fees", "Fills in: “" + SUGGESTED_PAYMENT_NOTE + "”", fee),
        ], intro="These details are printed on your invoices. They stay on this PC.")

    def money_section():
        def currency_ok(v):
            return "" if v else "Type a currency symbol (it can be letters, like R or Kr)."

        def tax_ok(v):
            try:
                money.parse_rate(v)
                return ""
            except money.MoneyError as exc:
                return str(exc)
        papers = list(PAPER)
        paper = combo(papers, papers.index(s.paper) if s.paper in papers else 0)
        paper.setAccessibleName("Invoice paper")
        paper.currentTextChanged.connect(lambda t: win.update_setting(paper=t))
        cur = text_field("currency", "Currency symbol", currency_ok)
        cur.setMaxLength(4)
        tax = text_field("default_tax", "Usual tax %", tax_ok)
        return section("Money", [
            SettingRow("Currency symbol", "$, €, £, ₦, R…", cur), cur.error_label,
            SettingRow("Usual tax %", "0 for none. New invoices start with it.", tax), tax.error_label,
            SettingRow("Invoice paper", "", paper),
        ])

    def ledger_section():
        current = s.default_ledger or "None chosen yet"
        btns, f = flow_box()
        f.addWidget(_button("Use the open one", win.use_open_ledger_at_start))
        f.addWidget(_button("Clear", lambda: win.update_setting(default_ledger="", rebuild=True), "flat"))
        at_start = ToggleSwitch(s.open_default_on_start)
        at_start.setAccessibleName("Open this ledger when TekLedger starts")
        at_start.toggled.connect(lambda on: win.update_setting(open_default_on_start=on))
        clear = _button("Clear the list", win.clear_recent)
        recent = QWidget()
        rv = QVBoxLayout(recent)
        rv.setContentsMargins(0, 0, 0, 0)
        for p in s.recent_ledgers or ["None yet"]:
            rv.addWidget(label(breakable(p), "caption", wrap=True))
        return section("Ledger file", [
            SettingRow("Open at start", breakable(current) + "\nThe first ledger you open becomes this one.", btns),
            SettingRow("Open it when TekLedger starts", "", at_start),
            SettingRow("Recent ledgers", "The list under File ▾ → Recent Ledgers.", clear),
            recent,
        ], intro="TekLedger only opens .tekledger files, and opening one never changes it until you save an entry.")

    def updates_section():
        t = ToggleSwitch(s.check_updates_on_start)
        t.setAccessibleName("Check for updates at start-up")
        t.toggled.connect(lambda on: win.update_setting(check_updates_on_start=on))
        win.w_update_status = label(win.update_status, "caption", wrap=True)
        return section("Updates", [
            SettingRow("Check for updates at start-up",
                       "Off by default. When on, TekLedger asks GitHub once at start-up if a newer version exists. "
                       "Nothing about you or your ledger is sent.", t),
            SettingRow("Check for a newer TekLedger now", "", _button("Check now", lambda: win.check_updates(manual=True))),
            win.w_update_status,
        ])

    return [Section("shop", "Your shop", "home", shop), Section("money", "Money", "money", money_section),
            Section("ledger", "Ledger file", "folder", ledger_section), Section(APPEARANCE, "Appearance", "palette"),
            Section("updates", "Updates", "retry", updates_section)]
