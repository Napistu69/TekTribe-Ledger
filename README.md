<p align="center"><img src="docs/logo.png" width="128" alt="TekTribe Ledger logo: an open ledger with a gold coin and a tick"></p>

# TekTribe Ledger

A free Windows app for **keeping the books of a small shop**: money in, money out, customers' tabs,
invoices, bills, and simple reports. Written for shopkeepers, not accountants, so it speaks plain words.

Version **0.2.0**. MIT licensed. Free for anyone, for good.

- **No account, no subscription, no paywall.** Every feature is in the free download, and stays there.
- **Your ledger is one file on your PC** (a `.tekledger` file). You choose where it lives. Copy it, back it up, keep
  several.
- **Saved as you go.** Every entry goes into the file the moment you press Save. The bottom right corner says
  **All changes saved ✓**, and says **Not saved yet** while a form you've typed into is still open.
- **Nothing goes online.** No cloud, no tracking. The only network use is an update check that is **off** until you
  switch it on (or click *Check for updates*).
- **Your data is never locked or expired.** *Export everything* writes all of it to plain CSV files at any time,
  and the ledger file itself is an ordinary SQLite database that many free tools can open.
- **No card fees built in.** There is no "add a fee" feature. Invoices have a spot for a note such as
  *"No card fees here: pay by cash or card, same price."*

![The Home page with this month's numbers, the biggest tabs and the latest money in and out](docs/ui-dark-home.png)

*(All screenshots use invented sample data.)*

## Install

**Windows exe:** download `TekTribeLedger.exe` from the [Releases page](https://github.com/Napistu69/TekTribe-Ledger/releases)
once a release is published, put it anywhere, and double-click it. There is no installer. Each release has a `.sha256`
file if you want to check the download:

```
certutil -hashfile TekTribeLedger.exe SHA256
```

The exe is not code-signed, so Windows SmartScreen may say "unknown publisher". Choose *More info*, then *Run anyway*.

**Or run it from the source** (needs Python 3.12 or newer from python.org, with "tcl/tk" ticked):

```
pip install -r requirements.txt
python app.py
```

## First steps

1. **Make your ledger.** The first time, click **New Ledger** (or press **Ctrl+N**) and pick a name and a place (the
   app suggests `Documents\TekTribe Ledger\My shop.tekledger`). That file *is* your ledger. Next time it opens by
   itself.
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

## The File menu

| Item | Shortcut | What it does |
|---|---|---|
| **New Ledger…** | Ctrl+N | Makes a fresh, empty `.tekledger` file (for another shop, or a new year). |
| **Open Ledger…** | Ctrl+O | Opens a `.tekledger` ledger file. |
| **Recent Ledgers** | | The last few ledgers you had open, one click each. |
| **Save** | Ctrl+S | Nothing to do by hand: it tells you everything is saved (or that a form is still open). |
| **Back Up Now** | | One click: a full copy goes into a `Backups` folder beside your ledger, named with the date and time, for example `Backups\My shop backup 2026-12-07 143005.tekledger`. It tells you where it went. |
| **Save a Copy As…** | Ctrl+Shift+S | The same full copy, but you pick the name and place (a USB stick, say). |
| **Export Everything to CSV…** | | All your data as plain CSV files. |
| **Import People / Money In & Out from CSV…** | | Bring data in from another program or your bank. |
| **Settings…** | | See below. |

![The File menu](docs/ui-dark-file-menu.png)

## Saving: how it works

There is no "unsaved work" to lose. When you press **Save** in a form (a sale, a bill, an invoice...), that entry is
written into the ledger file straight away, all in one step: either all of it is in the file, or none of it is.
The bottom right corner shows what's going on:

- **Saving…** for the moment it's being written, then **Saved ✓**.
- **All changes saved ✓ · last change 14:30** when everything you've confirmed is in the file.
- **● Not saved yet** while a form you've typed into is still open. What's in that form isn't in the file until
  you press its Save button. Close it with Cancel and nothing changes.

![A half-filled form is open, so the corner says Not saved yet](docs/ui-dark-not-saved.png)

## Your data is yours

- **File > Back Up Now** makes a complete, openable copy of your ledger in one click (safe while the app is open).
  **File > Save a Copy As…** lets you choose where. Keep copies on a USB stick or another drive.
- **File > Export everything to CSV...** writes everything to a folder of plain CSV files: people, categories, every
  money row, invoices and their lines, bills, tabs, and the full ledger. Any spreadsheet can open them. There is no
  limit, no expiry, and nothing you have to pay to get your own data back.
- **More than one shop or year?** Use **File > New Ledger** or **Open Ledger** to keep separate files. Settings
  remembers which one opens at start, and **File > Recent Ledgers** lists the others.
- **Moving from another program?** **File > Import people from CSV...** and **Import money in & out from CSV...** read a
  CSV file you exported from your old bookkeeping program or your bank. You match each item (date, amount, name...) to a
  column in your file. The app checks every row first and adds nothing unless all of them are fine.

**Safe to open.** Opening a ledger file never changes it. The app checks a file before using it and refuses anything
that isn't a TekTribe Ledger file, was made by a newer version, or looks damaged, without touching it. Every change is saved
in one step, so a crash or power cut can't leave half a change behind.

## Settings

**Settings** (bottom left, or *File > Settings*) has your shop details for invoices, the logo, the payment note,
currency symbol, usual tax rate, Letter or A4 paper, which ledger file opens at start, the colour theme (five TekTribe
themes, dark and light), the font, the text size, and the screen scale. **Screen scale: Auto** follows Windows, and on a
4K screen left at 100% it steps up to 150% so everything stays crisp and readable. The update check is here too (off
until you switch it on), with links to GitHub and overseer.ae. **About** shows the version, licences and where your
ledger and settings live.

![Settings](docs/ui-dark-settings.png)

Settings are saved in `%APPDATA%\TekTribe\Ledger\config.json`. Your ledger is wherever you saved it.

## Good to know (version 0.2.0)

- Money is counted in whole cents, never with rounding guesswork: each line is rounded once, and tax once on the total.
- Amounts use a dot for cents (`12.50`). Dates are typed year-month-day (`2026-12-06`) or `today`.
- One currency per ledger file. No payroll, sales-tax filing or bank connection in this version.
- Payments on a tab can't be more than what's owed (no credit balances yet).
- Under the hood it is a proper double-entry ledger (every entry balances to zero), so later versions can add more
  without changing your ledger. You never have to see debits or credits.

## For developers

```
pip install -r requirements.txt
python -m unittest discover -s tests -v
```

GUI tests need a display (on Linux: `xvfb-run -a python -m unittest discover -s tests -v`) and skip themselves without
one. The 4K test needs a 3000+ px wide screen: `xvfb-run -a -s '-screen 0 3840x2160x24' python -m unittest discover -s tests -v`.
PDF content tests use `pdftotext` from poppler and skip without it.

**Build the Windows exe:** double-click `build_windows.bat` (or run `build_windows.ps1 -RunTests`). It builds under
`%USERPROFILE%\TekTribeTools\build-ledger`, writes nothing back into the source folder, and refuses to run from or into
`C:\TekTribe` or a Proton Drive folder. The finished exe runs a self-check (`TekTribeLedger.exe --diagnose out.json`).

`tools/capture_screens.py` makes the screenshots in `docs/` from invented sample data. `tools/make_icon.py` exports
the icon PNGs and `.ico` from `assets/icon.svg`.

## Licence

MIT (see [LICENSE](LICENSE)). Third-party parts and their licences: [NOTICE](NOTICE). ReportLab (BSD) makes the PDFs,
Pillow (MIT-CMU) reads pictures, charset-normalizer (MIT) helps ReportLab, and the DejaVu fonts (free licence) are
embedded in the PDFs. TekTribe Ledger is written from scratch and contains no code or files from any other bookkeeping
product.

[GitHub](https://github.com/Napistu69/TekTribe-Ledger) · [overseer.ae](https://overseer.ae)
