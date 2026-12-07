import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from decimal import Decimal

import fixtures
from tektribe_ledger.db import Contact, Invoice, Line
from tektribe_ledger.pdf import Shop, invoice_pdf

def _is_poppler(tool: str) -> bool:
    """True only for Poppler's tool. A different pdftotext on PATH (common on
    Windows CI images) can be found by shutil.which but then throws or emits
    mojibake, which is not a failure of the invoice PDF."""
    exe = shutil.which(tool)
    if not exe:
        return False
    try:
        proc = subprocess.run([exe, "-v"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return False
    banner = f"{proc.stdout}{proc.stderr}".lower()
    return "poppler" in banner


HAVE_PDFTOTEXT = _is_poppler("pdftotext")
HAVE_PDFINFO = _is_poppler("pdfinfo")
ICON = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "png", "icon-256.png")


def pdf_text(path):
    return subprocess.run(["pdftotext", "-layout", path, "-"], capture_output=True, text=True, check=True).stdout


class PopplerProbe(unittest.TestCase):
    def test_a_missing_tool_is_not_treated_as_poppler(self):
        self.assertFalse(_is_poppler("pdftotext-not-installed-xyz"))


class InvoicePdf(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="books-pdf-")
        self.b = fixtures.tmp_books(self.dir)
        self.inv = next(i for i in self.b.invoices() if len(i.lines) == 3)
        self.cust = self.b.contact(self.inv.contact_id)
        self.shop = Shop("Corner Market", "1 Market Street", "555-0100", "hi@corner.example", "Tax no. 123",
                         "Thank you!", ICON, "$", "Letter")

    def tearDown(self):
        self.b.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_writes_a_real_pdf(self):
        p = invoice_pdf(self.inv, self.cust, self.shop, os.path.join(self.dir, "a.pdf"))
        data = Path(p).read_bytes()
        self.assertTrue(data.startswith(b"%PDF-"))
        self.assertIn(b"%%EOF", data[-64:])
        self.assertFalse(os.path.exists(p + ".writing"))

    @unittest.skipUnless(HAVE_PDFTOTEXT, "needs poppler pdftotext")
    def test_content_and_totals(self):
        t = pdf_text(invoice_pdf(self.inv, self.cust, self.shop, os.path.join(self.dir, "a.pdf")))
        for s in ("Corner Market", "INVOICE", self.inv.number, "Lin's Bakery", "Honey, 1.5 kg jars",
                  "$12.99", "$77.94", "Subtotal", "$117.94", "Tax (8.875%)", "$10.47", "$128.41", "Paid", "$50.00",
                  "Still to pay", "$78.41", "No card fees here", "Weekly order", "Thank you!", "Tax no. 123",
                  "Due: 2026-12-16"):
            self.assertIn(s, t, s)

    @unittest.skipUnless(HAVE_PDFTOTEXT, "needs poppler pdftotext")
    def test_unicode_names_and_currency_symbols(self):
        for sym in ("€", "₦", "₹", "R"):
            shop = Shop(name="Mercado Señora Ñuñez", currency=sym)
            t = pdf_text(invoice_pdf(self.inv, Contact("Zoë Ångström"), shop, os.path.join(self.dir, "u.pdf")))
            with self.subTest(sym=sym):
                self.assertIn("Mercado Señora Ñuñez", t)
                self.assertIn("Zoë Ångström", t)
                self.assertIn(f"{sym}128.41", t)

    @unittest.skipUnless(HAVE_PDFTOTEXT, "needs poppler pdftotext")
    def test_paid_invoice_says_so_and_no_note_when_blank(self):
        self.b.mark_invoice_paid(self.inv.id, "2026-12-06")
        inv = self.b.invoice(self.inv.id)
        inv.payment_note = ""
        t = pdf_text(invoice_pdf(inv, self.cust, Shop(name="X"), os.path.join(self.dir, "p.pdf")))
        self.assertIn("PAID, thank you", t)
        self.assertNotIn("No card fees", t)

    def test_logo_is_embedded_and_broken_logo_is_ignored(self):
        with_logo = os.path.getsize(invoice_pdf(self.inv, self.cust, self.shop, os.path.join(self.dir, "l.pdf")))
        bad = os.path.join(self.dir, "bad.png")
        Path(bad).write_bytes(b"not an image")
        self.shop.logo = bad
        without = os.path.getsize(invoice_pdf(self.inv, self.cust, self.shop, os.path.join(self.dir, "n.pdf")))
        self.assertGreater(with_logo, without + 5000)

    def test_same_invoice_same_bytes(self):
        a = Path(invoice_pdf(self.inv, self.cust, self.shop, os.path.join(self.dir, "1.pdf"))).read_bytes()
        b = Path(invoice_pdf(self.inv, self.cust, self.shop, os.path.join(self.dir, "2.pdf"))).read_bytes()
        self.assertEqual(a, b)

    @unittest.skipUnless(HAVE_PDFTOTEXT and HAVE_PDFINFO, "needs poppler pdftotext and pdfinfo")
    def test_many_lines_flow_onto_more_pages(self):
        sales = self.b.find_or_add_category("Sales", "in")
        inv = Invoice(self.cust.id, "2026-12-01", [Line(f"Item {n}", Decimal(1), 100, sales) for n in range(90)])
        p = invoice_pdf(inv, self.cust, Shop(paper="A4"), os.path.join(self.dir, "long.pdf"))
        info = subprocess.run(["pdfinfo", p], capture_output=True, text=True).stdout
        pages = int([l for l in info.splitlines() if l.startswith("Pages:")][0].split()[1])
        self.assertGreaterEqual(pages, 2)
        self.assertIn("A4", info.replace("595.276 x 841.89", "A4"))
        t = pdf_text(p)
        self.assertIn("Item 89", t)
        self.assertIn("$90.00", t)


if __name__ == "__main__":
    unittest.main()
