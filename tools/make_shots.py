"""Render the README screenshots into docs/shots/ with invented sample data, offscreen (no screen needed).

    python tools/make_shots.py

Developer tool only. Uses the real window, so the pictures are what the app looks like (TekTribe Ember theme).
Set QT_QPA_FONTDIR on Windows if the fonts look odd; on Linux the box's own fonts are used.
"""
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
tmp = Path(tempfile.mkdtemp(prefix="tekledger-shots-"))
os.environ["TEKLEDGER_CONFIG"] = str(tmp / "cfg" / "config.json")
os.environ["TEKLEDGER_LEGACY_CONFIG"] = ""

from PySide6.QtWidgets import QApplication  # noqa: E402

import fixtures  # noqa: E402

OUT = ROOT / "docs" / "shots"
# name, page, width, height, text size (pt), interface scale (%), settings section or None
SHOTS = [("wide", "home", 1480, 900, 10, 100, None),
         ("invoices", "invoices", 1480, 900, 10, 100, None),
         ("narrow", "tabs", 900, 820, 10, 100, None),
         ("settings", None, 1480, 900, 10, 100, "shop"),
         ("about", "about", 1480, 900, 10, 100, None),
         ("large-text", "home", 1920, 1200, 16, 125, None)]


def pump(app, secs=0.2):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)


def main() -> None:
    app = QApplication.instance() or QApplication([])
    app.setStyle("Fusion")
    from tekledger.gui.theme import Appearance, ThemeManager, set_manager
    from tekledger.gui.window import TekLedgerWindow
    from tekledger.settings import Settings
    (tmp / "Corner Market").mkdir()
    books = fixtures.tmp_books(str(tmp / "Corner Market"), "Corner Market.tekledger")
    path = books.path
    books.close()
    OUT.mkdir(parents=True, exist_ok=True)
    for name, page, w, h, font, scale, section in SHOTS:
        set_manager(ThemeManager(Appearance(theme="tektribe", font_size=font, ui_scale=scale), tmp / f"{name}.json"))
        win = TekLedgerWindow(Settings(shop_name="Corner Market", payment_note="No card fees here."), interactive=False,
                              startup_checks=False, autoload=False)
        win.resize(w, h)
        win.show()
        pump(app, 0.1)
        win.open_books(path)
        win.filters.update(money_from="2026-12-01", money_to="2026-12-31", report="Money in")
        win.filters["tabs_open_only"] = True
        win.selected_tab = win.books.find_contact("Old Tom")
        win.navigate(page or "home")
        if section:
            win.open_settings(section)
        pump(app, 0.3)
        win.grab().save(str(OUT / f"{name}.png"))
        print("wrote", OUT / f"{name}.png")
        win._closing_ok = True
        win.close()
        win.deleteLater()
        pump(app, 0.05)


if __name__ == "__main__":
    main()
