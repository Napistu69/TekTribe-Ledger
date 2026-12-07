import hashlib
import os
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from decimal import Decimal

import fixtures
from tektribe_ledger.db import (APPLICATION_ID, Bill, Books, BooksError, Contact, Invoice, Line)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="books-test-")
        self.path = os.path.join(self.dir, "shop.tekledger")
        self.b = Books.create(self.path)
        self.sales = self.b.find_or_add_category("Sales", "in")
        self.stock = self.b.find_or_add_category("Stock & supplies", "out")
        self.rosa = self.b.save_contact(Contact("Rosa"))
        self.farm = self.b.save_contact(Contact("Farm", "supplier"))

    def tearDown(self):
        self.b.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def assertBalanced(self):
        self.assertEqual(self.b.unbalanced(), [])
        total = self.b.con.execute("SELECT COALESCE(SUM(amount),0) FROM postings").fetchone()[0]
        self.assertEqual(total, 0)


class FileSafety(Base):
    def test_new_file_is_ours_and_single_file(self):
        self.b.close()
        con = sqlite3.connect(self.path)
        self.assertEqual(con.execute("PRAGMA application_id").fetchone()[0], APPLICATION_ID)
        self.assertEqual(con.execute("PRAGMA journal_mode").fetchone()[0], "delete")
        con.close()
        self.assertEqual(sorted(os.listdir(self.dir)), ["shop.tekledger"])

    def test_opening_and_reading_never_changes_the_file(self):
        self.b.close()
        fixtures.tmp_books(self.dir, "full.tekledger").close()
        p = os.path.join(self.dir, "full.tekledger")
        before = sha(p)
        from tektribe_ledger import reports
        for _ in range(3):
            with Books.open(p) as b:
                b.money_rows(), b.invoices(), b.bills(), b.tabs(include_settled=True), b.contacts()
                for c in b.contacts():
                    b.tab(c.id), b.tab(c.id, "you_owe")
                for name in reports.REPORTS:
                    reports.run(b, name, "2026-01-01", "2026-12-31")
                reports.export_everything(b, os.path.join(self.dir, "exp"))
                b.backup_to(os.path.join(self.dir, "copy.tekledger"))
        self.assertEqual(sha(p), before)
        self.assertFalse([f for f in os.listdir(self.dir) if f.endswith(("-journal", "-wal", "-shm"))])

    def test_refuses_other_files_without_touching_them(self):
        other_db = os.path.join(self.dir, "other.tekledger")     # someone else's database, given our name
        con = sqlite3.connect(other_db)
        con.execute("CREATE TABLE t(x)")
        con.commit()
        con.close()
        text = os.path.join(self.dir, "notes.tekledger")
        Path(text).write_text("hello")
        empty = os.path.join(self.dir, "empty.tekledger")
        open(empty, "wb").close()
        plain = os.path.join(self.dir, "other.sqlite")
        shutil.copy2(other_db, plain)
        for p, words in ((other_db, "not a TekTribe Ledger"), (text, "isn't a TekTribe Ledger"), (empty, "isn't"),
                         (plain, "only opens .tekledger")):
            before = sha(p)
            with self.subTest(p=p), self.assertRaises(BooksError) as cm:
                Books.open(p)
            self.assertIn(words, str(cm.exception))
            self.assertEqual(sha(p), before)
        with self.assertRaises(BooksError):
            Books.open(os.path.join(self.dir, "missing.tekledger"))

    def test_refuses_newer_and_damaged_files(self):
        self.b.close()
        newer = os.path.join(self.dir, "newer.tekledger")
        shutil.copy(self.path, newer)
        con = sqlite3.connect(newer)
        con.execute("PRAGMA user_version = 99")
        con.close()
        with self.assertRaises(BooksError) as cm:
            Books.open(newer)
        self.assertIn("newer", str(cm.exception))
        broken = os.path.join(self.dir, "broken.tekledger")
        data = bytearray(Path(self.path).read_bytes())
        data[4096:8192] = b"\xff" * 4096           # wreck page 2
        Path(broken).write_bytes(bytes(data))
        before = sha(broken)
        with self.assertRaises(BooksError):
            Books.open(broken)
        self.assertEqual(sha(broken), before)

    def test_paths_with_spaces_accents_and_symbols(self):
        folder = os.path.join(self.dir, "Mi tienda Ñ #1 50% off")
        os.makedirs(folder)
        p = os.path.join(folder, "Libros café.tekledger")
        Books.create(p).close()
        before = sha(p)
        with Books.open(p) as b:
            self.assertEqual(b.contacts(), [])
        self.assertEqual(sha(p), before)

    def test_create_never_replaces_an_existing_file(self):
        before = sha(self.path)
        with self.assertRaises(BooksError):
            Books.create(self.path)
        self.assertEqual(sha(self.path), before)

    def test_failed_change_rolls_back_completely(self):
        before = self.b.counts()
        with self.assertRaises(AssertionError):
            with self.b._write():
                self.b.con.execute("INSERT INTO contacts(name) VALUES ('ghost')")
                self.b._post("money_in", "2026-01-01", [(self.b.account_id("till"), 100, None)])   # unbalanced
        self.assertEqual(self.b.counts(), before)
        self.assertIsNone(self.b.find_contact("ghost"))
        self.assertBalanced()

    def test_data_survives_reopen_and_backup_opens(self):
        self.b.record_money("in", "2026-03-01", 1999, self.sales, self.rosa, "sale")
        self.b.backup_to(os.path.join(self.dir, "bk.tekledger"))
        self.b.close()
        for p in (self.path, os.path.join(self.dir, "bk.tekledger")):
            with Books.open(p) as b:
                self.assertEqual([r.amount for r in b.money_rows()], [1999])
        self.b = Books.open(self.path)
        with self.assertRaises(BooksError):
            self.b.backup_to(self.path)

    def test_two_books_files_are_independent(self):
        other = Books.create(os.path.join(self.dir, "second.tekledger"))
        other.record_money("in", "2026-01-01", 500, other.find_or_add_category("Sales", "in"))
        self.assertEqual(self.b.money_rows(), [])
        self.assertEqual(len(other.money_rows()), 1)
        other.close()


class MoneyInOut(Base):
    def test_money_in_and_out_hit_till_and_categories(self):
        self.b.record_money("in", "2026-03-01", 1000, self.sales, note="till")
        self.b.record_money("out", "2026-03-02", 250, self.stock, self.farm)
        self.assertEqual(self.b.account_balance("till"), 750)
        self.assertEqual(self.b.account_balance(self.sales), -1000)       # income is a credit
        self.assertEqual(self.b.account_balance(self.stock), 250)
        rows = self.b.money_rows()
        self.assertEqual([(r.amount, r.what, r.contact_name) for r in rows],
                         [(-250, "Stock & supplies", "Farm"), (1000, "Sales", "")])
        self.assertBalanced()

    def test_change_and_delete(self):
        tx = self.b.record_money("in", "2026-03-01", 1000, self.sales)
        self.b.record_money("in", "2026-03-05", 1234, self.sales, tx_id=tx)
        self.assertEqual([(r.date, r.amount) for r in self.b.money_rows()], [("2026-03-05", 1234)])
        self.b.delete_transaction(tx)
        self.assertEqual(self.b.money_rows(), [])
        self.assertBalanced()

    def test_wrong_category_kind_and_bad_amounts(self):
        with self.assertRaises(BooksError):
            self.b.record_money("in", "2026-01-01", 100, self.stock)
        for bad in (0, -5):
            with self.assertRaises(ValueError):
                self.b.record_money("in", "2026-01-01", bad, self.sales)
        with self.assertRaises(TypeError):
            self.b.record_money("in", "2026-01-01", 1.10, self.sales)      # floats are refused outright
        self.assertEqual(self.b.money_rows(), [])

    def test_filters(self):
        self.b.record_money("in", "2026-02-28", 1, self.sales)
        self.b.record_money("in", "2026-03-01", 2, self.sales)
        self.b.record_money("out", "2026-03-31", 3, self.stock)
        self.b.record_money("in", "2026-04-01", 4, self.sales)
        self.assertEqual(sorted(abs(r.amount) for r in self.b.money_rows("2026-03-01", "2026-03-31")), [2, 3])
        self.assertEqual([r.amount for r in self.b.money_rows("2026-03-01", "2026-03-31", "in")], [2])

    def test_starting_cash_replaces_itself(self):
        self.b.set_starting_cash("2026-01-01", 50000)
        self.b.set_starting_cash("2026-01-01", 60000)
        self.assertEqual(self.b.starting_cash(), ("2026-01-01", 60000))
        self.assertEqual(self.b.account_balance("till"), 60000)
        self.b.set_starting_cash("2026-01-01", 0)
        self.assertEqual(self.b.account_balance("till"), 0)
        self.assertBalanced()


class InvoicesAndTabs(Base):
    def inv(self, **kw):
        lines = kw.pop("lines", [Line("Honey", Decimal("1.5"), 1299, self.sales), Line("Eggs", Decimal(2), 450, self.sales)])
        return Invoice(self.rosa, kw.pop("date", "2026-03-01"), lines, **kw)

    def test_totals_with_tax(self):
        iid = self.b.save_invoice(self.inv(tax_rate=Decimal("8.875")))
        i = self.b.invoice(iid)
        self.assertEqual((i.subtotal, i.tax, i.total, i.paid, i.balance), (2849, 253, 3102, 0, 3102))
        self.assertEqual(i.number, "INV-0001")
        self.assertEqual(self.b.account_balance("owed_to_you", contact_id=self.rosa), 3102)
        self.assertEqual(self.b.account_balance("sales_tax"), -253)
        self.assertBalanced()

    def test_numbering_and_uniqueness(self):
        self.b.save_invoice(self.inv(number="A-0099"))
        self.assertEqual(self.b.next_invoice_number(), "INV-0100")
        with self.assertRaises(BooksError):
            self.b.save_invoice(self.inv(number="A-0099"))

    def test_payments_status_and_overpay(self):
        iid = self.b.save_invoice(self.inv())
        self.assertEqual(self.b.invoice(iid).status, "unpaid")
        self.b.record_invoice_payment(iid, "2026-03-02", 1000)
        self.assertEqual(self.b.invoice(iid).status, "part")
        with self.assertRaises(BooksError):
            self.b.record_invoice_payment(iid, "2026-03-02", 99999)
        self.b.mark_invoice_paid(iid, "2026-03-03")
        i = self.b.invoice(iid)
        self.assertEqual((i.paid, i.balance, i.status), (2849, 0, "paid"))
        self.assertEqual(self.b.account_balance("till"), 2849)
        self.b.mark_invoice_unpaid(iid)
        self.assertEqual(self.b.invoice(iid).paid, 0)
        self.assertEqual(self.b.account_balance("till"), 0)
        self.assertBalanced()

    def test_overdue(self):
        iid = self.b.save_invoice(self.inv(date="2020-01-01", due_date="2020-01-31"))
        self.assertEqual(self.b.invoice(iid).status, "overdue")

    def test_edit_keeps_ledger_in_step_and_guards_payments(self):
        iid = self.b.save_invoice(self.inv())
        self.b.record_invoice_payment(iid, "2026-03-02", 2000)
        i = self.b.invoice(iid)
        i.lines = [Line("Honey", Decimal(1), 1500, self.sales)]
        with self.assertRaises(BooksError):
            self.b.save_invoice(i)                      # 15.00 < 20.00 already paid
        i.lines = [Line("Honey", Decimal(2), 1500, self.sales)]
        self.b.save_invoice(i)
        self.assertEqual(self.b.account_balance("owed_to_you", contact_id=self.rosa), 1000)
        i.contact_id = self.b.save_contact(Contact("Someone else"))
        with self.assertRaises(BooksError):
            self.b.save_invoice(i)
        self.assertBalanced()

    def test_delete_invoice_removes_its_payments(self):
        iid = self.b.save_invoice(self.inv())
        self.b.record_invoice_payment(iid, "2026-03-02", 500)
        self.b.delete_invoice(iid)
        self.assertEqual(self.b.counts()["transactions"], 0)
        self.assertEqual(self.b.account_balance("till"), 0)

    def test_validation(self):
        with self.assertRaises(BooksError):
            self.b.save_invoice(self.inv(lines=[]))
        with self.assertRaises(BooksError):
            self.b.save_invoice(self.inv(lines=[Line("Rent?", Decimal(1), 100, self.stock)]))
        with self.assertRaises(BooksError):
            self.b.save_invoice(self.inv(lines=[Line("", Decimal(1), 100, self.sales)]))
        with self.assertRaises(BooksError):
            self.b.save_invoice(self.inv(due_date="2026-02-01"))

    def test_community_tab_running_balance_and_fifo_payment(self):
        self.b.add_to_tab(self.rosa, "2026-03-01", "Bread", 450, self.sales)
        self.b.add_to_tab(self.rosa, "2026-03-02", "Milk", 300, self.sales)
        self.b.add_to_tab(self.rosa, "2026-03-03", "Eggs", 600, self.sales)
        self.b.pay_tab(self.rosa, "2026-03-04", 800)          # bread 450 + milk 300 + 50 of eggs
        invs = sorted(self.b.invoices(self.rosa), key=lambda i: i.date)
        self.assertEqual([i.balance for i in invs], [0, 0, 550])
        rows = self.b.tab(self.rosa)
        self.assertEqual([r.balance for r in rows], [450, 750, 1350, 900, 600, 550])
        self.assertEqual(rows[0].what, "INV-0001: Bread")
        self.assertEqual(sum(r.charge for r in rows) - sum(r.payment for r in rows), 550)
        with self.assertRaises(BooksError):
            self.b.pay_tab(self.rosa, "2026-03-05", 551)
        (s,) = self.b.tabs()
        self.assertEqual((s.name, s.owed_to_you, s.you_owe), ("Rosa", 550, 0))
        self.assertBalanced()


class Bills(Base):
    def test_bill_lifecycle(self):
        bid = self.b.save_bill(Bill(self.farm, "2026-03-01", 32000, self.stock, "F-1", "veg", "2099-03-15"))
        self.assertEqual(self.b.account_balance("you_owe"), -32000)
        self.b.record_bill_payment(bid, "2026-03-05", 12000)
        b = self.b.bill(bid)
        self.assertEqual((b.paid, b.balance, b.status), (12000, 20000, "part"))
        with self.assertRaises(BooksError):
            self.b.record_bill_payment(bid, "2026-03-05", 20001)
        self.b.mark_bill_paid(bid, "2026-03-06")
        self.assertEqual(self.b.bill(bid).status, "paid")
        self.assertEqual(self.b.account_balance("till"), -32000)
        self.assertEqual(self.b.tabs(), [])
        self.b.mark_bill_unpaid(bid)
        (s,) = self.b.tabs()
        self.assertEqual(s.you_owe, 32000)
        b = self.b.bill(bid)
        b.amount = 30000
        self.b.save_bill(b)
        self.assertEqual(self.b.account_balance("you_owe"), -30000)
        self.b.delete_bill(bid)
        self.assertEqual(self.b.counts()["transactions"], 0)
        self.assertBalanced()


class ContactsAndCategories(Base):
    def test_contacts(self):
        self.assertEqual([c.name for c in self.b.contacts("customer")], ["Rosa"])
        self.assertEqual([c.name for c in self.b.contacts("supplier")], ["Farm"])
        c = self.b.contact(self.rosa)
        c.kind, c.phone = "both", "555"
        self.b.save_contact(c)
        self.assertEqual(self.b.contact(self.rosa).phone, "555")
        self.assertEqual(self.b.find_contact("rosa"), self.rosa)
        with self.assertRaises(BooksError):
            self.b.save_contact(Contact("  "))

    def test_people_with_records_stay(self):
        self.b.add_to_tab(self.rosa, "2026-03-01", "Bread", 450, self.sales)
        with self.assertRaises(BooksError):
            self.b.delete_contact(self.rosa)
        self.b.delete_contact(self.farm)
        self.assertEqual([c.name for c in self.b.contacts()], ["Rosa"])

    def test_categories(self):
        new = self.b.add_category("Honey sales", "in")
        with self.assertRaises(BooksError):
            self.b.add_category("Honey sales", "in")
        self.b.rename_category(new, "Honey")
        self.assertIn("Honey", [r["name"] for r in self.b.categories("in")])
        self.assertEqual(self.b.remove_category(new), "deleted")
        self.b.record_money("in", "2026-01-01", 100, self.sales)
        self.assertEqual(self.b.remove_category(self.sales), "hidden")
        self.assertNotIn("Sales", [r["name"] for r in self.b.categories("in")])
        self.assertEqual(self.b.money_rows()[0].what, "Sales")      # history keeps its name
        self.assertEqual(self.b.add_category("Sales", "in"), self.sales)   # brings it back
        with self.assertRaises(BooksError):
            self.b.rename_category(self.b.account_id("till"), "x")

    def test_sample_books_balance(self):
        b = fixtures.tmp_books(self.dir, "sample.tekledger")
        self.assertEqual(b.unbalanced(), [])
        self.assertEqual(b.con.execute("SELECT SUM(amount) FROM postings").fetchone()[0], 0)
        b.close()


if __name__ == "__main__":
    unittest.main()
