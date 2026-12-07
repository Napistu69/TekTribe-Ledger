"""Invented sample books for tests and screenshots (no real people or shops)."""
from __future__ import annotations

import os
from decimal import Decimal

from tektribe_ledger.db import Bill, Books, Contact, Invoice, Line


def sample_books(path: str, month: str = "2026-12") -> Books:
    b = Books.create(path)
    cat = lambda n, k="in": b.find_or_add_category(n, k)  # noqa: E731
    sales, stock, rent, power = cat("Sales"), cat("Stock & supplies", "out"), cat("Rent", "out"), cat("Power & water", "out")
    people = {}
    for name, kind, phone in [("Rosa Méndez", "customer", "555-0141"), ("Old Tom", "customer", "555-0199"),
                              ("The Okafor family", "customer", ""), ("Lin's Bakery", "both", "555-0120"),
                              ("Green Valley Farm", "supplier", "555-0177"), ("Ana Kowalski", "customer", "")]:
        people[name] = b.save_contact(Contact(name, kind, phone, address="Market Street" if kind != "customer" else ""))
    d = lambda day: f"{month}-{day:02d}"  # noqa: E731
    b.set_starting_cash(d(1), 150000)
    b.record_money("in", d(1), 18450, sales, note="Saturday market")
    b.record_money("in", d(2), 9275, sales, note="Till, Sunday")
    b.record_money("in", d(3), 2500, cat("Donations & gifts"), people["Ana Kowalski"], "Community jar")
    b.record_money("out", d(1), 60000, rent, note="December rent")
    b.record_money("out", d(4), 4210, power)
    b.add_to_tab(people["Old Tom"], d(1), "Bread, milk and eggs", 785, sales)
    b.add_to_tab(people["Old Tom"], d(3), "Coffee beans 500 g", 650, sales)
    b.pay_tab(people["Old Tom"], d(4), 500, "Cash")
    b.add_to_tab(people["Rosa Méndez"], d(2), "Vegetable box", 1800, sales)
    b.add_to_tab(people["The Okafor family"], d(5), "Rice 10 kg and beans", 2340, sales)
    inv = Invoice(people["Lin's Bakery"], d(2), [Line("Honey, 1.5 kg jars", Decimal("6"), 1299, sales),
                                                Line("Free-range eggs (tray of 30)", Decimal("4"), 875, sales),
                                                Line("Delivery", Decimal("1"), 500, sales)],
                  due_date=d(16), tax_rate=Decimal("8.875"), notes="Weekly order",
                  payment_note="No card fees here: pay by cash or card, same price.")
    iid = b.save_invoice(inv)
    b.record_invoice_payment(iid, d(5), 5000, "Part payment")
    b.save_bill(Bill(people["Green Valley Farm"], d(1), 32000, stock, "GVF-1182", "Vegetables and eggs", d(15)))
    bid = b.save_bill(Bill(people["Lin's Bakery"], d(3), 4800, stock, "LB-77", "Bread for the week"))
    b.mark_bill_paid(bid, d(4))
    return b


def tmp_books(folder: str, name="shop.tekledger", **kw) -> Books:
    return sample_books(os.path.join(folder, name), **kw)
