"""Screenshots of the real GUI with invented sample books (safe to publish), plus a PNG of a sample invoice PDF.

Needs a display. On Linux:
    xvfb-run -a -s '-screen 0 1600x1000x24'  python tools/capture_screens.py docs
    xvfb-run -a -s '-screen 0 3840x2160x24' python tools/capture_screens.py docs --4k
"""
import os
import subprocess
import sys
import tempfile
import tkinter as tk

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "tests"))
TMP = tempfile.mkdtemp(prefix="ledger-shots-")
os.environ["TEKTRIBE_LEDGER_CONFIG"] = os.path.join(TMP, "config.json")

from PIL import ImageGrab  # noqa: E402

import fixtures  # noqa: E402
from tektribe_ledger import dialogs  # noqa: E402
from tektribe_ledger.gui import App  # noqa: E402
from tektribe_ledger.settings import SUGGESTED_PAYMENT_NOTE, Settings  # noqa: E402


def grab(win, path):
    win.update()
    win.update_idletasks()
    x, y, w, h = win.winfo_rootx(), win.winfo_rooty(), win.winfo_width(), win.winfo_height()
    ImageGrab.grab(bbox=(x, y, x + w, y + h), xdisplay=os.environ.get("DISPLAY")).save(path, optimize=True)
    print("saved", path, f"{w}x{h}")


def grab_union(wins, path):
    """One picture covering several windows (the main window plus a menu or form on top of it)."""
    for w in wins:
        w.update()
        w.update_idletasks()
    boxes = [(w.winfo_rootx(), w.winfo_rooty(), w.winfo_rootx() + w.winfo_width(), w.winfo_rooty() + w.winfo_height())
             for w in wins]
    bbox = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
    ImageGrab.grab(bbox=bbox, xdisplay=os.environ.get("DISPLAY")).save(path, optimize=True)
    print("saved", path, f"{bbox[2] - bbox[0]}x{bbox[3] - bbox[1]}")


def main(out, four_k=False):
    os.makedirs(out, exist_ok=True)
    b = fixtures.tmp_books(TMP)
    path = b.path
    b.close()
    root = tk.Tk()
    root.geometry("+0+0")
    s = Settings(shop_name="Corner Market", shop_address="1 Market Street\nRiverside", shop_phone="555-0100",
                 shop_email="hello@corner.example", payment_note=SUGGESTED_PAYMENT_NOTE,
                 logo_path=os.path.join(HERE, "assets", "png", "icon-256.png"))
    app = App(root, s, path, interactive=False)
    pre = "4k-" if four_k else "ui-"
    pages = [("Home", "home"), ("Tabs", "tabs"), ("Money in & out", "money"), ("Invoices", "invoices"),
             ("Bills", "bills"), ("People", "people"), ("Reports", "report")]
    if four_k:
        pages = pages[:2] + [pages[3]]
    for page, name in pages:
        app.selected_tab = app.books.find_contact("Old Tom")
        app.show(page)
        grab(root, os.path.join(out, f"{pre}dark-{name}.png"))
    app.show("Invoices")
    inv = [i for i in app.books.invoices() if len(i.lines) > 1][0]
    d = dialogs.InvoiceDialog(app, app.books.invoice(inv.id))
    grab(d.win, os.path.join(out, f"{pre}dark-invoice.png"))
    d.cancel()
    app.show("Home")
    menu = app.file_menu
    menu.post(root.winfo_rootx() + 20, root.winfo_rooty() + 20)
    grab_union([root, menu], os.path.join(out, f"{pre}dark-file-menu.png"))
    menu.unpost()
    app.show("Money in & out")
    d = dialogs.MoneyDialog(app, "in")
    d.win.geometry(f"+{root.winfo_rootx() + 260}+{root.winfo_rooty() + 120}")
    d.v_amount.set("12.")                      # half typed: the corner says "Not saved yet"
    grab_union([root, d.win], os.path.join(out, f"{pre}dark-not-saved.png"))
    d.cancel()
    if four_k:
        root.destroy()
        return
    app.filters["report"] = "Who owes what"
    app.show("Reports")
    grab(root, os.path.join(out, f"{pre}dark-report-owes.png"))
    for cls, name in ((dialogs.SettingsDialog, "settings"), (dialogs.AboutDialog, "about"),
                      (lambda a: dialogs.TabChargeDialog(a, a.books.find_contact("Old Tom")), "add-to-tab")):
        d = cls(app)
        grab(d.win, os.path.join(out, f"{pre}dark-{name}.png"))
        d.cancel()
    pdf = app.invoice_to_pdf(inv.id, os.path.join(TMP, "invoice.pdf"))
    subprocess.run(["pdftoppm", "-png", "-r", "80", "-singlefile", pdf, os.path.join(out, "invoice-pdf")], check=True)
    print("saved", os.path.join(out, "invoice-pdf.png"))
    root.destroy()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "docs", "--4k" in sys.argv)
