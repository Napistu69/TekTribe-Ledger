<p align="center"><img src="docs/logo.png" width="128" alt="TekTribe Books logo: an open ledger with a gold coin and a tick"></p>

# TekTribe Books

A free Windows app for **keeping the books of a small shop**: money in, money out, customers' tabs,
invoices, bills, and simple reports. Written for shopkeepers, not accountants, so it speaks plain words.

Version **0.1.0**. MIT licensed. Free for anyone, for good.

- **No account, no subscription, no paywall.** Every feature is in the free download, and stays there.
- **Your books are one file on your PC.** You choose where it lives. Copy it, back it up, keep several.
- **Nothing goes online.** No cloud, no tracking. The only network use is an update check that is **off** until you
  switch it on (or click *Check for updates*).
- **Your data is never locked or expired.** *Export everything* writes all of it to plain CSV files at any time,
  and the books file itself is an ordinary SQLite database that many free tools can open.
- **No card fees built in.** There is no "add a fee" feature. Invoices have a spot for a note such as
  *"No card fees here: pay by cash or card, same price."*

![The Home page with this month's numbers, the biggest tabs and the latest money in and out](docs/ui-dark-home.png)

*(All screenshots use invented sample books.)*

## Install

**Windows exe:** download `TekTribeBooks.exe` from the [Releases page](https://github.com/Napistu69/TekTribe-Books/releases)
once a release is published, put it anywhere, and double-click it. There is no installer. Each release has a `.sha256`
file if you want to check the download:

```
certutil -hashfile TekTribeBooks.exe SHA256
```

The exe is not code-signed, so Windows SmartScreen may say "unknown publisher". Choose *More info*, then *Run anyway*.

**Or run it from the source** (needs Python 3.12 or newer from python.org, with "tcl/tk" ticked):

```
pip install -r requirements.txt
python app.py
```

## First steps

1. **Start your books.** The first time, click **Start new books** and pick a name and a place (the app suggests
   `Documents\TekTribe Books\My shop.tekbooks`). That file *is* your books. Next time it opens by itself.
2. **Fill in your shop.** Open **Settings** and type your shop name, address, phone and email (they go on your
   invoices), your currency symbol, and a logo if you have one.
3. **Starting cash.** On **Money in & out**, click **Starting cash...** and type what was in the till and the bank on
   the day you began. Then "In the till & bank" on the Home page matches real life.

## Everyday use

### Money in and money out
**+ Money in** for a sale, a donation or any money that comes in. **+ Money out** for rent, stock, the power bill.
Each one has a date, an amount, a **category**, a note, and who it was with (type a new name and they're added).
The list can show this month, last month, this year, everything, or any dates you type. Double-click a row to change it.
**Categories...** lets you add, rename or remove categories. One that's been used is hidden instead of deleted, so old
records keep their names.

### Tabs (the corkboard)
For regulars who pay later. On **Tabs**, pick a person (or type a new name) and click **+ Add to a tab**: what it was
for and how much. Their tab shows every charge and payment, oldest first, with the running total, just like the
card on the corkboard. When they pay, click **Record a payment**: it goes to their oldest charges first.
**Save tab as CSV** gives you a copy to print or send. Every charge gets an invoice number, so you can also print it.

![A customer's tab with charges, a payment and the running total](docs/ui-dark-tabs.png)

### Invoices
**+ New invoice**: pick the customer, add lines (description, quantity, price, category), and the totals add up as you
type. Add a tax rate if you charge one. The **payment note** prints in a box on the invoice; the button
*Use "no card fees" note* fills in a friendly one. **Save and make PDF** saves it and makes a PDF you can print or email.
Mark invoices **paid** or **not paid**, or record part payments. Overdue ones are shown in amber.

![The invoice window](docs/ui-dark-invoice.png)
![The PDF it makes](docs/invoice-pdf.png)

### Bills
Bills from your suppliers that you still have to pay: who from, how much, by when. Record payments, or mark them
paid in one click. What you owe shows on the Home page and in **Who owes what**.

### People
Customers, regulars and suppliers with phone, email, address and notes, and what each one owes you (or you owe them).

![The people list](docs/ui-dark-people.png)

### Reports
Pick a report and the dates, then **Save as CSV** to open it in a spreadsheet.

- **Money in:** what the shop earned, by category. A sale on someone's tab counts on the day it's added.
- **Money out:** what the shop spent, by category (bills count on their bill date).
- **Net:** money in minus money out, plus the cash that actually went into and out of the till, and what's in the till now.
- **Who owes what:** each person's open tab and each unpaid bill on the last day you picked, plus what was added
  and paid inside your dates.

![The Who owes what report](docs/ui-dark-report-owes.png)

## Your data is yours

- **File > Save a backup copy...** makes a complete copy of your books (safe to do while the app is open).
  Keep copies on a USB stick or another drive.
- **File > Export everything to CSV...** writes everything to a folder of plain CSV files: people, categories, every
  money row, invoices and their lines, bills, tabs, and the full ledger. Any spreadsheet can open them. There is no
  limit, no expiry, and nothing you have to pay to get your own data back.
- **More than one shop or year?** Use **File > Start new books** or **Open books...** to keep separate files. Settings
  remembers which one opens at start, and **File > Open recent** lists the others.
- **Moving from another program?** **File > Import people from CSV...** and **Import money in & out from CSV...** read a
  CSV file you exported from your old bookkeeping program or your bank. You match each item (date, amount, name...) to a
  column in your file. The app checks every row first and adds nothing unless all of them are fine.

**Safe to open.** Opening a books file never changes it. The app checks a file before using it and refuses anything
that isn't TekTribe Books, was made by a newer version, or looks damaged, without touching it. Every change is saved
in one step, so a crash or power cut can't leave half a change behind.

## Settings

**Settings** (bottom left, or *File > Settings*) has your shop details for invoices, the logo, the payment note,
currency symbol, usual tax rate, Letter or A4 paper, which books file opens at start, the colour theme (five TekTribe
themes, dark and light), the font, the text size, and the screen scale. **Screen scale: Auto** follows Windows, and on a
4K screen left at 100% it steps up to 150% so everything stays crisp and readable. The update check is here too (off
until you switch it on), with links to GitHub and overseer.ae. **About** shows the version, licences and where your
books and settings live.

![Settings](docs/ui-dark-settings.png)

Settings are saved in `%APPDATA%\TekTribe\Books\config.json`. Your books are wherever you saved them.

## Good to know (version 0.1.0)

- Money is counted in whole cents, never with rounding guesswork: each line is rounded once, and tax once on the total.
- Amounts use a dot for cents (`12.50`). Dates are typed year-month-day (`2026-12-06`) or `today`.
- One currency per books file. No payroll, sales-tax filing or bank connection in this version.
- Payments on a tab can't be more than what's owed (no credit balances yet).
- Under the hood it is a proper double-entry ledger (every entry balances to zero), so later versions can add more
  without changing your books. You never have to see debits or credits.

## For developers

```
pip install -r requirements.txt
python -m unittest discover -s tests -v
```

GUI tests need a display (on Linux: `xvfb-run -a python -m unittest discover -s tests -v`) and skip themselves without
one. The 4K test needs a 3000+ px wide screen: `xvfb-run -a -s '-screen 0 3840x2160x24' python -m unittest discover -s tests -v`.
PDF content tests use `pdftotext` from poppler and skip without it.

**Build the Windows exe:** double-click `build_windows.bat` (or run `build_windows.ps1 -RunTests`). It builds under
`%USERPROFILE%\TekTribeTools\build-books`, writes nothing back into the source folder, and refuses to run from or into
`C:\TekTribe` or a Proton Drive folder. The finished exe runs a self-check (`TekTribeBooks.exe --diagnose out.json`).

`tools/capture_screens.py` makes the screenshots in `docs/` from invented sample books. `tools/make_icon.py` exports
the icon PNGs and `.ico` from `assets/icon.svg`.

## Licence

MIT (see [LICENSE](LICENSE)). Third-party parts and their licences: [NOTICE](NOTICE). ReportLab (BSD) makes the PDFs,
Pillow (MIT-CMU) reads pictures, charset-normalizer (MIT) helps ReportLab, and the DejaVu fonts (free licence) are
embedded in the PDFs. TekTribe Books is written from scratch and contains no code or files from any other bookkeeping
product.

[GitHub](https://github.com/Napistu69/TekTribe-Books) · [overseer.ae](https://overseer.ae)
