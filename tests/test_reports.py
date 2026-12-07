import csv
import os
import shutil
import tempfile
import unittest
from pathlib import Path

import fixtures
from tektribe_ledger import importer, reports
from tektribe_ledger.db import Books, BooksError


def read(path):
    with open(path, encoding="utf-8-sig", newline="") as fh:
        return list(csv.reader(fh))


class Reports(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="books-rep-")
        self.b = fixtures.tmp_books(self.dir, month="2026-12")

    def tearDown(self):
        self.b.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_money_in_by_category(self):
        r = reports.run(self.b, "Money in", "2026-12-01", "2026-12-31")
        got = dict(r.rows)
        # sales: 184.50 + 92.75 cash + tabs 7.85 + 6.50 + 18.00 + 23.40 + invoice 117.94 (tax is not income)
        self.assertEqual(got["Sales"], 18450 + 9275 + 785 + 650 + 1800 + 2340 + 11794)
        self.assertEqual(got["Donations & gifts"], 2500)
        self.assertEqual(r.totals["Total money in"], sum(got.values()))

    def test_money_out_and_net(self):
        out = reports.run(self.b, "Money out", "2026-12-01", "2026-12-31")
        self.assertEqual(dict(out.rows), {"Rent": 60000, "Power & water": 4210, "Stock & supplies": 32000 + 4800})
        net = reports.run(self.b, "Net", "2026-12-01", "2026-12-31")
        rows = dict(net.rows)
        inc = reports.run(self.b, "Money in", "2026-12-01", "2026-12-31").totals["Total money in"]
        self.assertEqual(rows["Net (in minus out)"], inc - out.totals["Total money out"])
        cash_in = 18450 + 9275 + 2500 + 500 + 5000        # sales, donation, tab payment, invoice payment
        cash_out = 60000 + 4210 + 4800
        self.assertEqual(rows["Cash into the till"], cash_in)
        self.assertEqual(rows["Cash out of the till"], cash_out)
        self.assertEqual(rows["In the till & bank on 2026-12-31"], 150000 + cash_in - cash_out)

    def test_date_filter_edges_are_inclusive(self):
        one = reports.run(self.b, "Money out", "2026-12-01", "2026-12-01")
        self.assertEqual(dict(one.rows), {"Rent": 60000, "Stock & supplies": 32000})
        self.assertEqual(reports.run(self.b, "Money out", "2026-11-01", "2026-11-30").rows, [])
        swapped = reports.run(self.b, "Money out", "2026-12-01", "2026-11-01")     # backwards dates still work
        self.assertEqual(swapped.start, "2026-11-01")

    def test_who_owes_what(self):
        r = reports.run(self.b, "Who owes what", "2026-12-01", "2026-12-31")
        rows = {x[0]: x[1:] for x in r.rows}
        self.assertEqual(rows["Old Tom"], [785 + 650, 500, 935, 0])
        self.assertEqual(rows["Green Valley Farm"], [0, 0, 0, 32000])
        self.assertEqual(r.totals["Owed to you"], 935 + 1800 + 2340 + (12841 - 5000))
        # as of a day before Tom's payment, he owed the full amount
        early = {x[0]: x[1:] for x in reports.run(self.b, "Who owes what", "2026-12-01", "2026-12-03").rows}
        self.assertEqual(early["Old Tom"][2], 1435)
        self.assertNotIn("The Okafor family", early)            # their tab starts on the 5th

    def test_report_csv(self):
        r = reports.run(self.b, "Money in", "2026-12-01", "2026-12-31")
        p = os.path.join(self.dir, "in.csv")
        reports.report_csv(r, p)
        rows = read(p)
        self.assertEqual(rows[0], ["Category", "Amount"])
        self.assertIn(["Sales", "%.2f" % (dict(r.rows)["Sales"] / 100)], rows)
        self.assertIn(["Total money in", "%.2f" % (r.totals["Total money in"] / 100)], rows)
        self.assertTrue(Path(p).read_bytes().startswith(b"\xef\xbb\xbf"))       # Excel-friendly UTF-8

    def test_csv_cells_cannot_become_formulas(self):
        self.assertEqual(reports.safe_cell("=HYPERLINK(1)"), "'=HYPERLINK(1)")
        self.assertEqual(reports.safe_cell("@cmd"), "'@cmd")
        self.assertEqual(reports.safe_cell("-12.50"), "-12.50")
        self.assertEqual(reports.safe_cell("Rosa"), "Rosa")

    def test_export_everything(self):
        files = reports.export_everything(self.b, os.path.join(self.dir, "all"))
        names = sorted(os.path.basename(f) for f in files)
        self.assertEqual(names, sorted(["contacts.csv", "categories.csv", "money.csv", "invoices.csv",
                                        "invoice_lines.csv", "bills.csv", "tabs.csv", "ledger.csv", "README.txt"]))
        led = read(os.path.join(self.dir, "all", "ledger.csv"))
        head, body = led[0], led[1:]
        debit, credit = head.index("debit"), head.index("credit")
        from decimal import Decimal
        tot = sum(Decimal(r[debit] or 0) for r in body) - sum(Decimal(r[credit] or 0) for r in body)
        self.assertEqual(tot, 0)
        n_postings = self.b.con.execute("SELECT COUNT(*) FROM postings").fetchone()[0]
        self.assertEqual(len(body), n_postings)
        people = read(os.path.join(self.dir, "all", "contacts.csv"))
        self.assertEqual(len(people) - 1, len(self.b.contacts()))
        self.assertIn("Rosa Méndez", [r[1] for r in people])
        inv = read(os.path.join(self.dir, "all", "invoices.csv"))
        self.assertIn("78.41", [r[9] for r in inv])               # Lin's Bakery still owed

    def test_exported_csv_imports_back(self):
        reports.export_everything(self.b, os.path.join(self.dir, "all"))
        fresh = Books.create(os.path.join(self.dir, "fresh.tekledger"))
        data = importer.read_csv(os.path.join(self.dir, "all", "contacts.csv"))
        res = importer.import_contacts(fresh, data, importer.guess_mapping(data.header, importer.CONTACT_FIELDS))
        self.assertEqual(res.added, len(self.b.contacts()))
        self.assertEqual(sorted(c.name for c in fresh.contacts()), sorted(c.name for c in self.b.contacts()))
        fresh.close()


class Import(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="books-imp-")
        self.b = Books.create(os.path.join(self.dir, "s.tekledger"))

    def tearDown(self):
        self.b.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def write(self, text, name="in.csv", enc="utf-8"):
        p = os.path.join(self.dir, name)
        Path(p).write_bytes(text.encode(enc))
        return importer.read_csv(p)

    def test_contacts_with_mapping_and_duplicates(self):
        d = self.write("Customer,Phone,E-mail,Type\nRosa,555,r@x.example,Customer\nFarm Co,,,Vendor\nrosa,,,\n,1,,\n")
        m = importer.guess_mapping(d.header, importer.CONTACT_FIELDS)
        self.assertEqual((m["name"], m["phone"], m["email"], m["kind"]), (0, 1, 2, 3))
        res = importer.import_contacts(self.b, d, m)
        self.assertEqual(res.problems, ["Row 5: no name."])
        self.assertEqual(self.b.contacts(), [])                     # all or nothing
        d.rows = d.rows[:3]
        res = importer.import_contacts(self.b, d, m)
        self.assertEqual((res.added, res.skipped), (2, 1))
        self.assertEqual({c.name: c.kind for c in self.b.contacts()}, {"Rosa": "customer", "Farm Co": "supplier"})

    def test_money_with_signed_amount_column(self):
        d = self.write("Date,Description,Amount,Category,Name\n12/01/2026,Market day,\"1,250.00\",Sales,\n"
                       "12/02/2026,Rent,-600.00,Rent,Landlord Ltd\n12/03/2026,Nothing,0,,\n"
                       "12/04/2026,Card fee,(0.50),Card & bank fees,Bank\n")
        m = importer.guess_mapping(d.header, importer.MONEY_FIELDS)
        self.assertEqual((m["date"], m["amount"], m["category"], m["note"]), (0, 2, 3, 1))
        res = importer.import_money(self.b, d, m, "MDY")
        self.assertEqual((res.added, res.skipped, res.problems), (3, 1, []))
        rows = sorted(self.b.money_rows(), key=lambda r: r.date)
        self.assertEqual([(r.date, r.amount, r.what) for r in rows],
                         [("2026-12-01", 125000, "Sales"), ("2026-12-02", -60000, "Rent"),
                          ("2026-12-04", -50, "Card & bank fees")])
        self.assertEqual(self.b.find_contact("Landlord Ltd") is not None, True)
        self.assertEqual(self.b.unbalanced(), [])

    def test_money_with_in_and_out_columns_and_new_categories(self):
        d = self.write("Posted;Deposit;Withdrawal;Memo;Account\n2026-12-01;10.00;;Sale;Honey\n"
                       "2026-12-02;;3.25;Bags;Packaging\n", name="bank.csv")
        m = importer.guess_mapping(d.header, importer.MONEY_FIELDS)
        m["category"] = 4
        res = importer.import_money(self.b, d, m)
        self.assertEqual(res.added, 2)
        self.assertEqual(sorted(res.new_categories), ["Honey", "Packaging"])
        self.assertEqual(self.b.account_balance("till"), 675)

    def test_bad_rows_stop_everything(self):
        d = self.write("date,amount\n2026-12-01,5\nnot a date,6\n2026-12-03,abc\n")
        res = importer.import_money(self.b, d, importer.guess_mapping(d.header, importer.MONEY_FIELDS))
        self.assertEqual(len(res.problems), 2)
        self.assertTrue(res.problems[0].startswith("Row 3:"))
        self.assertEqual(self.b.money_rows(), [])
        with self.assertRaises(BooksError):
            importer.import_money(self.b, d, {"date": None})

    def test_windows_1252_file(self):
        d = self.write("Name\nCafé Señora\n", enc="cp1252")
        importer.import_contacts(self.b, d, {"name": 0})
        self.assertEqual(self.b.contacts()[0].name, "Café Señora")


if __name__ == "__main__":
    unittest.main()
