"""GUI tests: they drive the real windows. They need a display (Windows, or `xvfb-run -a` on Linux) and skip
themselves without one. The 4K test needs a 3000+ px wide screen:
    xvfb-run -a -s '-screen 0 3840x2160x24' python -m unittest discover -s tests -v
Settings go to a temp folder; every ledger file is invented sample data."""
import os
import shutil
import tempfile
import tkinter as tk
import unittest

os.environ["TEKTRIBE_LEDGER_CONFIG"] = os.path.join(tempfile.mkdtemp(prefix="books-gui-cfg-"), "config.json")


def _display_ok():
    try:
        r = tk.Tk()
        r.destroy()
        return True
    except tk.TclError:
        return False


HAVE_DISPLAY = _display_ok()

if HAVE_DISPLAY:
    import fixtures
    from tektribe_ledger import config, dates, dialogs, scaling
    from tektribe_ledger import theme as T
    from tektribe_ledger.db import Books
    from tektribe_ledger.gui import PAGES, App
    from tektribe_ledger.settings import Settings
    from tektribe_ledger.ui import row_height


def pump(root, n=3):
    for _ in range(n):
        root.update()
        root.update_idletasks()


def all_widgets(w):
    yield w
    for c in w.winfo_children():
        yield from all_widgets(c)


@unittest.skipUnless(HAVE_DISPLAY, "no display (use xvfb-run -a)")
class GuiBase(unittest.TestCase):
    scale = 100

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="books-gui-")
        b = fixtures.tmp_books(self.dir)
        self.path = b.path
        b.close()
        self.root = tk.Tk()
        s = Settings(shop_name="Corner Market", ui_scale=self.scale)
        self.app = App(self.root, s, self.path, interactive=False)
        pump(self.root)

    def tearDown(self):
        try:
            if self.app.books:
                self.app.books.close()
            self.root.destroy()
        except tk.TclError:
            pass
        shutil.rmtree(self.dir, ignore_errors=True)


class Pages(GuiBase):
    def test_every_page_renders_with_data(self):
        for p in PAGES:
            with self.subTest(page=p):
                self.app.show(p)
                pump(self.root)
                self.assertEqual(self.app.title.cget("text"), p)
                self.assertTrue(self.app.content.winfo_children())

    def test_home_numbers(self):
        cards = [w.cget("text") for w in all_widgets(self.app.content) if isinstance(w, tk.Label)]
        tab_total = sum(t.owed_to_you for t in self.app.books.tabs())
        self.assertIn(self.app.fmt(tab_total), cards)
        self.assertIn(self.app.fmt(self.app.books.account_balance("till")), cards)

    def test_tabs_page_shows_selected_ledger(self):
        tom = self.app.books.find_contact("Old Tom")
        self.app.selected_tab = tom
        self.app.show("Tabs")
        pump(self.root)
        self.assertEqual(self.app.tabs_tree.selected(), str(tom))
        texts = [w.cget("text") for w in all_widgets(self.app.tab_detail) if isinstance(w, tk.Label)]
        self.assertIn("Old Tom", texts)
        self.assertIn(self.app.fmt(935), texts)
        # suppliers aren't on the corkboard
        names = [self.app.tabs_tree.tv.item(i)["values"][0] for i in self.app.tabs_tree.tv.get_children()]
        self.assertNotIn("Green Valley Farm", names)
        self.app.v_tab_search.set("rosa")
        pump(self.root)
        self.assertEqual(len(self.app.tabs_tree.tv.get_children()), 1)

    def test_money_filter_and_totals(self):
        self.app.filters.update(money_from="2026-12-01", money_to="2026-12-01", money_kind="Money out")
        self.app.show("Money in & out")
        pump(self.root)
        self.assertEqual(len(self.app.money_tree.tv.get_children()), 1)    # rent (bill isn't paid out yet)
        self.assertIn("Out of the till $600.00", self.app.money_totals.cget("text"))

    def test_welcome_when_no_books(self):
        self.app.books.close()
        self.app.books = None
        self.app.refresh()
        self.assertEqual(self.app.title.cget("text"), "Welcome")


class Dialogs(GuiBase):
    def test_money_in_with_new_person(self):
        self.app.show("Money in & out")
        d = dialogs.MoneyDialog(self.app, "in")
        d.v_amount.set("12.345")
        self.assertFalse(d.ok())
        self.assertIn("2 decimal", d.error.cget("text"))
        d.v_amount.set("12.34")
        d.v_who.set("New Neighbour")
        d.v_note.set("jam")
        self.assertTrue(d.ok())
        r = [r for r in self.app.books.money_rows() if r.note == "jam"][0]
        self.assertEqual((r.amount, r.contact_name, r.what), (1234, "New Neighbour", "Sales"))

    def test_add_to_tab_then_pay(self):
        d = dialogs.TabChargeDialog(self.app)
        d.v_who.set("Fresh Face")
        d.v_what.set("Apples")
        d.v_amount.set("3.50")
        self.assertTrue(d.ok())
        cid = self.app.books.find_contact("Fresh Face")
        self.assertEqual(self.app.page, "Home")
        self.app.selected_tab = cid
        self.app.show("Tabs")
        self.app.pay_selected_tab()
        p = self.app.last_dialog
        self.assertEqual(p.v_amount.get(), "3.50")
        p.v_amount.set("2")
        self.assertTrue(p.ok())
        self.assertEqual(self.app.books.account_balance("owed_to_you", contact_id=cid), 150)

    def test_invoice_dialog_live_totals_save_and_pdf(self):
        d = dialogs.InvoiceDialog(self.app)
        d.v_who.set("Lin's Bakery")
        d.v_tax.set("10")
        r = d.lines[0]
        r["desc"].set("Honey")
        r["qty"].set("1.5")
        r["price"].set("12.99")
        d.add_line()["desc"].set("Eggs")
        d.lines[1]["price"].set("4.00")
        pump(self.root)
        self.assertIn("Total $25.84", d.totals.cget("text"))          # 19.49 + 4.00, plus 2.35 tax
        pdf = os.path.join(self.dir, "out.pdf")
        d.save_and_pdf(pdf)
        self.assertEqual(d.pdf_path, pdf)
        with open(pdf, "rb") as fh:
            self.assertEqual(fh.read(5), b"%PDF-")
        inv = self.app.books.invoice(d.saved_id)
        self.assertEqual((inv.subtotal, inv.tax, inv.total), (2349, 235, 2584))
        self.assertEqual(inv.contact_name, "Lin's Bakery")

    def test_invoice_dialog_keeps_window_open_on_mistake(self):
        d = dialogs.InvoiceDialog(self.app)
        d.v_who.set("Someone")
        d.lines[0]["desc"].set("Thing")
        d.lines[0]["price"].set("abc")
        self.assertFalse(d.ok())
        self.assertIn("Line 1", d.error.cget("text"))
        self.assertTrue(d.win.winfo_exists())
        d.cancel()

    def test_edit_invoice_and_mark_paid_from_page(self):
        self.app.show("Invoices")
        inv = [i for i in self.app.books.invoices() if i.balance > 0][0]
        self.app.inv_tree.select(inv.id)
        self.app.mark_invoice_paid()
        self.assertEqual(self.app.books.invoice(inv.id).status, "paid")
        self.app.inv_tree.select(inv.id)
        self.app.mark_invoice_unpaid()
        self.assertEqual(self.app.books.invoice(inv.id).paid, 0)

    def test_bill_and_contact_dialogs(self):
        d = dialogs.BillDialog(self.app)
        d.v_who.set("Water Co")
        d.v_amount.set("45.00")
        d.v_what.set("Water")
        self.assertTrue(d.ok())
        b = [b for b in self.app.books.bills() if b.contact_name == "Water Co"][0]
        self.assertEqual(b.amount, 4500)
        c = dialogs.ContactDialog(self.app, self.app.books.contact(b.contact_id))
        c.v_phone.set("555-0000")
        self.assertTrue(c.ok())
        self.assertEqual(self.app.books.contact(b.contact_id).phone, "555-0000")

    def test_import_dialog(self):
        p = os.path.join(self.dir, "people.csv")
        with open(p, "w", encoding="utf-8") as fh:
            fh.write("Display Name,Phone\nImported One,1\nImported Two,2\n")
        d = dialogs.ImportDialog(self.app, "contacts", p)
        self.assertEqual(d.mapping()["name"], 0)
        self.assertTrue(d.ok())
        self.assertIsNotNone(self.app.books.find_contact("Imported Two"))

    def test_starting_cash_and_categories(self):
        d = dialogs.StartingCashDialog(self.app)
        d.v_amount.set("2000")
        self.assertTrue(d.ok())
        self.assertEqual(self.app.books.starting_cash()[1], 200000)
        c = dialogs.CategoriesDialog(self.app)
        c.v_name.set("Honey")
        c.add("in")
        self.assertIn("Honey", [r["name"] for r in self.app.books.categories("in")])
        c.cancel()

    def test_settings_save_rebuilds_and_persists(self):
        d = dialogs.SettingsDialog(self.app)
        d.v["shop_name"].set("Market Co-op")
        d.v["currency"].set("€")
        d.v_theme.set(T.PRESETS["light"]["label"])
        self.assertTrue(d.ok())
        pump(self.root)
        self.assertEqual(Settings.load().shop_name, "Market Co-op")
        self.assertFalse(Settings.load().check_updates_on_start)        # stays off unless switched on
        self.assertEqual(T.PALETTE["dark"], False)
        self.assertTrue(self.app.fmt(100).startswith("€"))
        self.assertTrue(os.path.dirname(config.config_path()))

    def test_about_shows_links(self):
        d = dialogs.AboutDialog(self.app)
        texts = [w.cget("text") for w in all_widgets(d.win) if isinstance(w, tk.Label)]
        self.assertIn("overseer.ae", texts)
        self.assertTrue(any("github" in t.lower() for t in texts))
        s = dialogs.SettingsDialog(self.app)
        texts = [w.cget("text") for w in all_widgets(s.win) if isinstance(w, tk.Label)]
        self.assertIn("overseer.ae", texts)
        self.assertTrue(any("GitHub" in t for t in texts))

    def test_export_backup_and_tab_csv(self):
        files = self.app.export_everything(self.dir)
        self.assertEqual(len(files), 9)
        self.app.selected_tab = self.app.books.find_contact("Old Tom")
        p = self.app.save_tab_csv(os.path.join(self.dir, "tom.csv"))
        with open(p, encoding="utf-8-sig") as fh:
            self.assertIn("9.35", fh.read())
        self.app.show("Reports")
        self.assertTrue(os.path.isfile(self.app.save_report_csv(os.path.join(self.dir, "r.csv"))))

    def test_switching_books_files(self):
        other = os.path.join(self.dir, "second.tekledger")
        self.assertTrue(self.app.new_books(other[:-len(".tekledger")]))
        self.assertEqual(self.app.books.path, other)
        self.assertEqual(self.app.books.counts()["contacts"], 0)
        self.assertTrue(self.app.open_books(self.path))
        self.assertGreater(self.app.books.counts()["contacts"], 0)
        self.assertEqual(self.app.settings.recent_ledgers[:2], [os.path.abspath(self.path), os.path.abspath(other)])
        bad = os.path.join(self.dir, "x.tekledger")
        with open(bad, "w") as fh:
            fh.write("not books")
        self.assertFalse(self.app.open_books(bad))
        self.assertEqual(self.app.books.path, self.path)                # still on the good file


class Scaling(GuiBase):
    scale = 200

    def test_explicit_200_percent_scales_fonts_and_rows(self):
        self.assertAlmostEqual(scaling.factor(), 2.0)
        self.assertEqual(scaling.px(10), 20)
        expected = 96 * 2 / 72
        got = float(self.root.tk.call("tk", "scaling"))
        # Tk on some Windows runners reports a slightly off scaling (e.g. 2.67588
        # vs 2.66667). Stay within 1%; that is still a real 200% scale.
        self.assertAlmostEqual(got, expected, delta=expected * 0.01)
        f = self.app.fonts
        self.assertGreaterEqual(f.body.metrics("linespace"), 26)        # 10 pt at 192 dpi is about 27 px
        self.assertGreater(row_height(f), f.body.metrics("linespace"))

    def test_nothing_is_clipped(self):
        pump(self.root)
        # Like the 4K tests: a short or narrow display squeezes a 200% window, so
        # a clipped label there is the screen, not the layout.
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        if sw < 1280 or sh < 800:
            self.skipTest(f"needs at least a 1280x800 display to check 200% layout (got {sw}x{sh})")
        expected = 96 * 2 / 72
        got = float(self.root.tk.call("tk", "scaling"))
        # 1 px slack is the normal check. Fractional Tk scaling on some runners
        # is a couple of pixels off; keep the tight check when scaling is clean.
        slack = 4 if abs(got - expected) > 0.005 else 1
        for p in PAGES:
            self.app.show(p)
            pump(self.root)
            for w in all_widgets(self.root):
                if isinstance(w, tk.Label) and w.cget("text") and w.winfo_ismapped():
                    with self.subTest(page=p, text=w.cget("text")[:30]):
                        self.assertGreaterEqual(w.winfo_height() + slack, w.winfo_reqheight())


@unittest.skipUnless(HAVE_DISPLAY, "no display (use xvfb-run -a)")
class FourK(GuiBase):
    scale = 0      # Auto, like a fresh install

    def setUp(self):
        r = tk.Tk()
        wide = r.winfo_screenwidth()
        r.destroy()
        if wide < 3000:
            self.skipTest("needs a 3000+ px wide screen (run: xvfb-run -a -s '-screen 0 3840x2160x24' ...)")
        super().setUp()

    def test_auto_scale_on_4k_is_crisp_not_tiny(self):
        self.assertGreaterEqual(scaling.factor(), 1.5)
        self.assertGreaterEqual(self.root.winfo_width(), 1700)          # real pixels, not a stretched bitmap
        f = self.app.fonts
        self.assertGreaterEqual(f.body.metrics("linespace"), 19)
        from tkinter import ttk
        self.assertEqual(int(ttk.Style(self.root).lookup("Treeview", "rowheight")), row_height(f))
        for p in PAGES:
            self.app.show(p)
            pump(self.root)
            self.assertLessEqual(self.root.winfo_reqwidth(), self.root.winfo_screenwidth())

    def test_4k_screenshot_has_real_detail(self):
        from PIL import ImageGrab
        self.app.show("Tabs")
        pump(self.root, 5)
        x, y, w, h = (self.root.winfo_rootx(), self.root.winfo_rooty(), self.root.winfo_width(),
                      self.root.winfo_height())
        img = ImageGrab.grab(bbox=(x, y, x + w, y + h), xdisplay=os.environ.get("DISPLAY"))
        self.assertGreaterEqual(img.width, 1700)
        self.assertGreater(len(set(img.convert("L").resize((400, 250)).getdata())), 40)


if __name__ == "__main__":
    unittest.main()
