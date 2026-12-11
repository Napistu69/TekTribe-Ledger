"""Nothing overlaps, nothing is cut short, and nothing scrolls sideways, from a narrow window up to 28 pt text
at 200% on a 4K screen, on every page, every Settings section, About, the big forms and a message.

Offscreen. Window sizes are logical pixels: 2560 is a 4K screen at 150%; 2100 stands in for Windows fonts that
run wider than the box's (at 28 pt/200% the page gets only about 830 px beside the sidebar). The ledger's file
name in the status strip is the one control allowed to end in "…" (its whole path is in its tooltip).
"""
import os

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QPoint, QRect  # noqa: E402
from PySide6.QtGui import QFontMetrics  # noqa: E402
from PySide6.QtWidgets import (QComboBox, QLabel, QLayout, QPushButton, QStyle,  # noqa: E402
                               QStyleOptionComboBox, QWidget)

from conftest import pump  # noqa: E402

FONT_MAX, SCALE_MAX = 28, 200
BIG = [(2560, 1400), (2100, 1400)]
NARROW = [(900, 800), (1000, 800)]
PAGES = ["welcome", "home", "tabs", "money", "invoices", "bills", "people", "reports", "about"]
SECTIONS = ("shop", "money", "ledger", "appearance", "updates")


# ---- helpers ------------------------------------------------------------------------------------
def shown(w: QWidget) -> bool:
    return w.isVisible() and w.width() > 0 and w.height() > 0


def layout_widgets(lay: QLayout) -> list[QWidget]:
    out = []
    for i in range(lay.count()):
        item = lay.itemAt(i)
        if item.widget() is not None:
            out.append(item.widget())
        elif item.layout() is not None:
            out += layout_widgets(item.layout())
    return out


def describe(w: QWidget) -> str:
    t = getattr(w, "_label", None) or (w.text() if hasattr(w, "text") and callable(w.text) else "")
    return f"{type(w).__name__}({t!r})" if t else (w.accessibleName() or type(w).__name__)


def overlaps(root: QWidget) -> list[str]:
    bad = []
    for w in [root] + root.findChildren(QWidget):
        if not shown(w) or w.layout() is None:
            continue
        kids = [k for k in layout_widgets(w.layout()) if shown(k)]
        for i, a in enumerate(kids):
            for b in kids[i + 1:]:
                if a.geometry().adjusted(0, 0, -1, -1).intersects(b.geometry().adjusted(0, 0, -1, -1)):
                    bad.append(f"{describe(a)} overlaps {describe(b)}")
    return bad


def cut_short(root: QWidget, allowed=()) -> list[str]:
    """Controls whose words do not fit, so they would be clipped or end in '…'."""
    from tekledger.gui.parts import RecordTable
    from tekledger.gui.theme.widgets import ElidedLabel, IconTextButton, NavButton, SegmentedControl
    bad = []
    for w in [root] + root.findChildren(QWidget):
        if not shown(w) or w in allowed:
            continue
        if isinstance(w, RecordTable):
            bad += w.problems()
            sb = w.view.horizontalScrollBar()
            if sb.maximum() > 0:
                bad.append(f"{w.accessibleName()} scrolls sideways by {sb.maximum()}px")
        elif isinstance(w, ElidedLabel):
            if QFontMetrics(w.font()).horizontalAdvance(w._full) > w.width():
                bad.append(f"ElidedLabel {w._full!r}")
        elif isinstance(w, QLabel):
            if w.text() and not w.wordWrap() and w.textFormat() != 1 and "<" not in w.text():
                need = QFontMetrics(w.font()).horizontalAdvance(w.text())
                if need > w.contentsRect().width() + 1:
                    bad.append(f"label {w.text()!r} needs {need}px, has {w.contentsRect().width()}px")
        elif isinstance(w, IconTextButton):
            if w.width() < w.sizeHint().width() - 1:
                bad.append(f"button {w._label!r} ({w.width()}px of {w.sizeHint().width()}px)")
        elif isinstance(w, QPushButton) and w.text():
            if w.width() < w.sizeHint().width() - 1:
                bad.append(f"button {w.text()!r}")
        elif isinstance(w, SegmentedControl):
            if w._seg_widths(w.width()) != w._natural_widths():
                bad.append(f"segments {[t for _, t in w.items]}")
        elif isinstance(w, NavButton):
            ok = (w.toolTip() == w.text()) if w.icon_only_mode else w.text_room() >= w.label_width()
            if not ok:
                bad.append(f"nav {w.text()!r}")
        elif isinstance(w, QComboBox):
            opt = QStyleOptionComboBox()
            w.initStyleOption(opt)
            field = w.style().subControlRect(QStyle.CC_ComboBox, opt, QStyle.SC_ComboBoxEditField, w)
            if QFontMetrics(w.font()).horizontalAdvance(w.currentText()) > field.width() + 1:
                bad.append(f"combo {w.currentText()!r} is cut ({field.width()}px for its text)")
    return bad


def inside(win, w: QWidget) -> bool:
    r = QRect(w.mapTo(win, QPoint(0, 0)), w.size())
    return r.left() >= 0 and r.right() <= win.width()


def deep_ledger(tmp_path, ledger) -> str:
    """The sample ledger in a long folder with a long name, so the strip has to cope."""
    import shutil
    deep = tmp_path / ("a_really_long_folder_name_" * 3) / "Corner Market books"
    deep.mkdir(parents=True)
    dest = deep / "Corner Market and Community Pantry ledger 2026.tekledger"
    shutil.copy(ledger, dest)
    return str(dest)


def page_problems(win, key: str) -> list[str]:
    if key != "welcome":
        win.filters.update(money_from="0001-01-01", money_to="9999-12-31", report="Money in")
        win.navigate("tabs")                                    # busy pages: everything shown, a tab picked
    win.navigate(key)
    pump(0.15)
    page = win.pages[key]
    bad = []
    if page.scroll.horizontalScrollBar().maximum() != 0:
        bad.append(f"{key} scrolls sideways by {page.scroll.horizontalScrollBar().maximum()}px")
    bad += overlaps(page) + cut_short(page)
    bad += cut_short(win.titlebar) + cut_short(win.sidebar)
    bad += overlaps(win.strip) + cut_short(win.strip, allowed={win.strip.ledger})
    bad += overlaps(win.strip.parentWidget())                    # the strip never covers the page above it
    if win.strip.height() < win.strip.heightForWidth(win.strip.width()):
        bad.append(f"the status strip is {win.strip.height()}px tall but needs {win.strip.heightForWidth(win.strip.width())}px")
    return [f"{key}: {b}" for b in bad]


def settings_problems(win) -> list[str]:
    bad = []
    for key in SECTIONS:
        win.open_settings(key)
        pump(0.12)
        panel = win.settings_panel
        sa = panel.pages[key]
        if sa.horizontalScrollBar().maximum() != 0:
            bad.append(f"settings {key} is wider than the window")
        bad += [f"settings {key}: {b}" for b in overlaps(sa.widget()) + cut_short(sa.widget())]
        navs = list(panel.nav_buttons.values())
        bad += [f"settings nav: {b}" for b in cut_short(navs[0].parentWidget())]
    win.settings_panel.close_panel()
    return bad


def form_problems(win, form) -> list[str]:
    pump(0.15)
    bad = [] if inside(win, form.panel) else ["the form sticks out of the window"]
    body = form.scroll if hasattr(form, "scroll") else None
    if body is not None and body.horizontalScrollBar().maximum() != 0:
        bad.append("the form scrolls sideways")
    bad += overlaps(form.panel) + cut_short(form.panel)
    return [f"{form.title_text if hasattr(form, 'title_text') else type(form).__name__}: {b}" for b in bad]


# ---- every page, narrow and at large text ---------------------------------------------------------------------
@pytest.mark.parametrize("width,height", NARROW)
def test_narrow_window_every_page(make_window, ledger, tmp_path, width, height):
    win = make_window(deep_ledger(tmp_path, ledger), width=width, height=height)
    assert win.width() == width
    bad = []
    for key in PAGES[1:]:
        bad += page_problems(win, key)
    bad += settings_problems(win)
    assert bad == []
    assert win.strip.ledger.toolTip() == win.books.path


@pytest.mark.parametrize("width,height", NARROW)
def test_narrow_window_welcome(make_window, ledger, width, height):
    win = make_window(width=width, height=height, recent_ledgers=[ledger, "C:\\Shop\\" + "long folder\\" * 6 + "x.tekledger"])
    assert page_problems(win, "welcome") == []


@pytest.mark.parametrize("width,height", BIG)
@pytest.mark.parametrize("key", PAGES)
def test_every_page_at_large_text(make_window, ledger, tmp_path, width, height, key):
    path = None if key == "welcome" else deep_ledger(tmp_path, ledger)
    win = make_window(path, width=width, height=height, font_size=FONT_MAX, ui_scale=SCALE_MAX,
                      recent_ledgers=[ledger])
    assert page_problems(win, key) == []


@pytest.mark.parametrize("width,height", BIG + [(1600, 1000)])
def test_settings_at_large_text(make_window, ledger, width, height):
    big = width >= 2000
    win = make_window(ledger, width=width, height=height, font_size=FONT_MAX if big else 10,
                      ui_scale=SCALE_MAX if big else 100,
                      recent_ledgers=[ledger, "C:\\TekTribe\\Shop\\" + "books\\" * 5 + "Corner Market.tekledger"])
    assert settings_problems(win) == []


def test_wide_window_back_and_forth(make_window, ledger):
    win = make_window(ledger, width=1700, height=1000)
    for w in (900, 1700, 1000, 2400):
        win.resize(w, 1000)
        pump(0.08)
        assert page_problems(win, "money") == [], w
        assert page_problems(win, "home") == [], w


def test_tables_are_tables_when_there_is_room(make_window, ledger):
    from tekledger.gui.parts import TABLE
    win = make_window(ledger, width=1800, height=1000)
    win.filters.update(money_from="0001-01-01", money_to="9999-12-31")
    win.navigate("money")
    pump(0.1)
    assert win.page.table.mode == TABLE


def test_tables_turn_into_cards_at_large_text(make_window, ledger):
    from tekledger.gui.parts import TABLE
    win = make_window(ledger, width=2100, height=1400, font_size=FONT_MAX, ui_scale=SCALE_MAX)
    win.filters.update(money_from="0001-01-01", money_to="9999-12-31")
    win.navigate("money")
    pump(0.1)
    assert win.page.table.mode != TABLE and win.page.table.problems() == []


# ---- forms and messages ----------------------------------------------------------------------------------------
@pytest.mark.parametrize("width,height,font,scale", [(w, h, FONT_MAX, SCALE_MAX) for w, h in BIG] + [(900, 800, 10, 100)])
def test_forms_fit_inside_the_window(make_window, ledger, tmp_path, width, height, font, scale):
    from tekledger.gui.forms import BillForm, CategoriesForm, InvoiceForm, MoneyForm, TabChargeForm
    win = make_window(ledger, width=width, height=height, font_size=font, ui_scale=scale)
    bad = []
    inv = win.books.invoices()[0]
    csv = tmp_path / "money.csv"
    csv.write_text("Date,Amount,What,Who\n2026-12-01,12.50,Sales,Rosa\n", encoding="utf-8")
    for make in (lambda: MoneyForm(win, "in"), lambda: TabChargeForm(win), lambda: InvoiceForm(win, inv),
                 lambda: BillForm(win), lambda: CategoriesForm(win), lambda: win.import_dialog("money", str(csv))):
        f = make()
        bad += form_problems(win, f)
        f.cancel() if not f.done else None
        f.close_form() if not f.done else None
    assert bad == []


@pytest.mark.parametrize("width,height", BIG)
def test_messages_fit_inside_the_window(make_window, ledger, width, height):
    win = make_window(ledger, width=width, height=height, font_size=FONT_MAX, ui_scale=SCALE_MAX)
    win.show_message("Couldn't open the ledger", "This isn't a TekLedger file. Nothing was changed.\n"
                     + "C:\\Shop\\" + "a_long_folder\\" * 6 + "x.tekledger",
                     buttons=[("Cancel", "flat", None), ("Close anyway", "primary", None)])
    pump(0.15)
    panel = win.message.panel
    assert inside(win, panel) and cut_short(panel) == [] and overlaps(panel) == []


def test_status_strip_really_shows_its_parts(make_window, ledger):
    """Regression: the strip's parts were once loose windows, so the strip looked empty (and nothing noticed)."""
    win = make_window(ledger, width=1400, height=900)
    strip = win.strip
    for part in (strip.ledger, strip.status, strip.save):
        assert part.parentWidget() is strip and part.isVisible() and part.width() > 0, part.accessibleName()
        assert QRect(0, 0, strip.width(), strip.height()).contains(part.geometry()), part.accessibleName()
    assert strip.ledger.x() < strip.status.x() < strip.save.x()
    assert win.stack.geometry().bottom() < strip.mapTo(win.stack.parentWidget(), QPoint(0, 0)).y() + 1


def test_status_strip_shows_the_saved_mark_whole_at_large_text(make_window, ledger, tmp_path):
    win = make_window(deep_ledger(tmp_path, ledger), width=2100, height=1400, font_size=FONT_MAX, ui_scale=SCALE_MAX)
    cat = win.books.find_or_add_category("Sales", "in")
    win.books.record_money("in", "2026-12-07", 100, cat)
    pump(0.05)
    assert win.strip.save.text() == "Saved \u2713"
    assert cut_short(win.strip, allowed={win.strip.ledger}) == [] and overlaps(win.strip) == []
    assert os.path.basename(win.books.path) == win.strip.ledger._full


def test_the_tests_measure_real_fonts(app):
    """The layout tests are only meaningful if text is measured with a real font (see conftest.py)."""
    from PySide6.QtGui import QFontDatabase, QFontInfo
    assert QFontDatabase.families(), "no fonts found: the layout tests would measure a fallback font"
    from tekledger.gui.theme.manager import manager
    assert QFontInfo(manager().ui_font(1.0, 400)).family() in QFontDatabase.families()
