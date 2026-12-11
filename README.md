<p align="center"><img src="docs/logo.png" width="128" alt="TekLedger logo: an open gold ledger book on an ember balance beam"></p>

# TekLedger

*Formerly **TekTribe Ledger**. Same app, same ledger files, new look and name.*

A free Windows app for **keeping the books of a small shop**: money in, money out, customers' tabs, invoices, bills
and simple reports. Written for shopkeepers, not accountants, so it speaks plain words.

Version **0.3.0**. MIT licensed. Free for anyone, for good.

- **No account, no subscription, no paywall.** Every feature is in the free download, and stays there.
- **Your ledger is one file on your PC** (a `.tekledger` file). You choose where it lives. Copy it, back it up, keep several.
- **Saved as you go.** Every entry goes into the file the moment you press Save. The bottom strip says
  **All changes saved ✓**, and **Not saved yet** while a form you've typed into is still open.
- **Nothing goes online.** No cloud, no tracking. The only network use is an update check that is **off** until you switch
  it on (or click *Check for updates*).
- **Your data is never locked or expired.** *Export Everything* writes all of it to plain CSV files at any time, and the
  ledger file itself is an ordinary SQLite database many free tools can open.
- **No card fees built in.** There is no "add a fee" feature, so there are no card fees to explain. Invoices have a spot for a note such as
  *"No card fees here: pay by cash or card, same price."* (one click fills it in).

![TekLedger's Home page: this month's numbers, the biggest tabs and the latest money in and out](docs/shots/wide.png)

*(All screenshots use invented sample data.)*

## What's new in 0.3.0

A new look, the same books. TekLedger uses the TekTribe glass look (warm dark "Ember" by default, with other themes and
your own colours in Settings), is crisp on 4K screens, and stays readable with big text: nothing overlaps or gets cut
off, even at very large text sizes. Forms open inside the window instead of in separate pop-ups. The name changed from
TekTribe Ledger to TekLedger; the GitHub project keeps its old name, **`Napistu69/TekTribe-Ledger`**, so old links still
work. Your `.tekledger` files open just as before, and your old settings are copied over once (the old file is never
touched). Full list: [CHANGELOG.md](CHANGELOG.md).

## Install

**Windows:** download the `TekLedger` folder (a zip) from the
[Releases page](https://github.com/Napistu69/TekTribe-Ledger/releases) once a release is published, unzip it anywhere, and
double-click **`TekLedger.exe`** inside. There is no installer. Keep the folder together: the other files in it are the
parts TekLedger is built on. **`LICENSE`** and **`NOTICE`** sit right beside `TekLedger.exe`.

The exe is not code-signed, so Windows SmartScreen may say "unknown publisher". Choose *More info*, then *Run anyway*.

**Or run it from the source** (needs Python 3.12 or newer from python.org):

```
pip install -r requirements.txt
python app.py
```

## First steps

1. **Make your ledger.** Click **New Ledger** (or press **Ctrl+N**) and pick a name and a place. Files always end in
   `.tekledger`. That file *is* your ledger. Next time it opens by itself.
2. **Fill in your shop.** Open **Settings → Your shop** and type your shop name, address, phone and email (they go on your
   invoices), your currency symbol, and a logo if you have one. Changes save as you type.
3. **Starting cash.** On **Money in & out**, click **Starting cash…** and type what was in the till and the bank on the day
   you began. Then "In the till & bank" on Home matches real life.

## Everyday use

- **Money in & out:** *Money in* for a sale or a donation, *Money out* for rent, stock, the power bill. Each has a date,
  an amount, a category, a note and who it was with (type a new name and they're added). Double-click a row to change it.
- **Tabs:** for regulars who pay later. *Add to a tab*, then *Take payment* when they pay (it goes to their oldest charges
  first). *Save as CSV* gives you a copy to print or send.
- **Invoices:** pick the customer, add lines, and the totals add up as you type. *Save & make PDF* makes a PDF to print or
  email. Mark invoices paid, or record part payments.
- **Bills:** what you owe your suppliers, and by when.
- **People:** customers and suppliers with phone, email and notes, and what each one owes (or is owed).
- **Reports:** money in, money out, net, and who owes what. *Save as CSV* opens in any spreadsheet.

![Invoices, with what each customer has paid and still owes](docs/shots/invoices.png)

![The PDF an invoice makes](docs/invoice-pdf.png)

## The File menu

| Item | Shortcut | What it does |
|---|---|---|
| **New Ledger…** | Ctrl+N | Makes a fresh, empty `.tekledger` file (another shop, or a new year). |
| **Open Ledger…** | Ctrl+O | Opens a `.tekledger` file. Nothing else is opened. |
| **Recent Ledgers** | | The last few ledgers, one click each. |
| **Save** | Ctrl+S | Nothing to do by hand: it tells you everything is saved (or that a form is still open). |
| **Back Up Now** | | One click: a full copy goes into a `Backups` folder beside your ledger, named with the date and time, and it tells you where. |
| **Save a Copy As…** | Ctrl+Shift+S | The same full copy, but you pick the name and place (a USB stick, say). |
| **Export Everything to CSV…** | | All your data as plain CSV files. |
| **Import People / Money In & Out from CSV…** | | Bring data in from another program or your bank. |
| **Settings…** / **About** | | Settings, and the version, licences and links. |

## Your data is yours

- **Back Up Now** and **Save a Copy As…** make a complete, openable copy of your ledger (safe while the app is open).
  Keep copies on a USB stick or another drive.
- **Export Everything to CSV…** writes people, categories, every money row, invoices and their lines, bills, tabs and the
  full ledger to plain CSV files. There is no limit, no expiry, and nothing to pay to get your own data back: your data is
  never locked.
- **Safe to open.** Opening a ledger never changes it. TekLedger checks a file first and refuses anything that isn't a
  TekLedger file, was made by a newer version, or looks damaged, without touching it. Every change is written in one step,
  so a crash or power cut can't leave half a change behind.
- Only `.tekledger` files are opened. Files from the very first test version (0.1.0) are not.

![Settings: your shop details](docs/shots/settings.png)

## Looks, big text and 4K

**Settings → Appearance** has the themes, the font, the text size and the screen scale. **Auto** follows Windows, and on a
4K screen it keeps everything crisp. With very large text, lists turn into easy-to-read cards and buttons wrap onto new
lines instead of being cut off.

![A narrow window: the lists and buttons rearrange to fit](docs/shots/narrow.png)

![Larger text and screen scale (16 pt at 125%)](docs/shots/large-text.png)

**Updates** (Settings → Updates) is **off** by default. **About** has the links to GitHub and overseer.ae, and where your
ledger and settings live.

![About TekLedger](docs/shots/about.png)

Settings are saved in `%APPDATA%\TekTribe\TekLedger`. Your ledger is wherever you saved it.

## Good to know

- Money is counted in whole cents, never with rounding guesswork: each line is rounded once, and tax once on the total.
- Amounts use a dot for cents (`12.50`). Dates are typed year-month-day (`2026-12-06`) or `today`.
- One currency per ledger file. No payroll, sales-tax filing or bank connection in this version.
- Under the hood it is a proper double-entry ledger (every entry balances to zero). You never have to see debits or credits.
- The invoice PDF keeps its green look for now.

## For developers

```
pip install -r requirements.txt pytest
python -m pytest tests -q
```

The GUI tests run without a screen (`QT_QPA_PLATFORM=offscreen`, set by `tests/conftest.py`). Layout tests check narrow
windows and 28 pt text at 200% on every page. PDF content tests use `pdftotext` from poppler and skip without it.

**Build the Windows folder:** double-click `build_windows.bat` (or run `build_windows.ps1 -RunTests`). It builds under
`%USERPROFILE%\TekTribeTools\build-ledger`, writes nothing back into the source folder, and refuses to run from or into
`C:\TekTribe` or a Proton Drive folder. The finished app runs a self-check (`TekLedger.exe --diagnose out.json`).

`tools/make_shots.py` renders the screenshots in `docs/shots/` from invented sample data. `tools/make_icon.py` exports
the icon PNGs and `.ico` from `assets/icon.svg`.

## Licence

MIT (see [LICENSE](LICENSE)). Third-party parts and their licences: [NOTICE](NOTICE). Qt for Python (LGPL) draws the
windows, ReportLab (BSD) makes the PDFs, Pillow (MIT-CMU) reads pictures, charset-normalizer (MIT) helps ReportLab, and
the DejaVu fonts (free licence) are embedded in the PDFs. TekLedger is written from scratch and contains no code or
files from any other bookkeeping product.

[GitHub](https://github.com/Napistu69/TekTribe-Ledger) · [overseer.ae](https://overseer.ae)
