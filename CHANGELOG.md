# Changelog

All notable changes. Versions follow [semantic versioning](https://semver.org).

## 0.2.0 - 2026-12-07

New name: **TekTribe Ledger** (it was TekTribe Tomes).

- New name everywhere: the window, About, Settings, the exe (`TekTribeLedger.exe`) and the GitHub link.
- Ledger files are `.tekledger`, and that's the only kind it opens. 0.1.0 files (`.tektomes`) are not opened:
  that name is kept for a different TekTribe file type later. (0.1.0 was only used for testing, so no data is lost.)
- Settings now live in `%APPDATA%\TekTribe\Ledger`. The first time, 0.1.0 settings (shop details, theme...) are
  copied over, leaving the old file exactly where it was; links to `.tektomes` files are left out.
- File menu tidied: New Ledger (Ctrl+N), Open Ledger (Ctrl+O), Recent Ledgers, Save (Ctrl+S, tells you everything is
  already saved), Back Up Now, Save a Copy As (Ctrl+Shift+S), then export, import, Settings and Exit.
- Saving you can see: the bottom right corner shows "Saving…", then "Saved ✓" and "All changes saved ✓", and
  "Not saved yet" while a form you've typed into is still open. Closing the app with such a form open asks first.
- Back Up Now: one click writes a full, openable copy into a `Backups` folder beside your ledger, named with the date
  and time, and tells you where it went. Every copy is checked before it's put in place.

## 0.1.0 - 2026-12-06 (as TekTribe Tomes)

First version.

- Money in and money out with date, amount, category, note and who it was with; editable categories.
- Starting cash, so the till and bank balance matches real life.
- Community tabs: add to someone's tab, see every charge and payment with a running total, record payments
  (oldest charges first), save a tab as CSV.
- Invoices with line items, quantities, optional tax, a payment note (for example "no card fees"), shop details
  and logo, saved as PDF. Paid, part paid, not paid and overdue.
- Bills from suppliers, with payments and paid / not paid.
- People: customers, regulars and suppliers.
- Reports: money in, money out, net (with the till), who owes what; any dates; save as CSV.
- Your data: one tomes file per shop, backup copy, export everything to CSV, import people and money rows from CSV
  with column matching.
- Double-entry ledger underneath; opening a tomes file never changes it; every change is all-or-nothing.
- Settings (shop details, currency, tax, paper, default tomes file, theme, font, size, screen scale), About,
  optional update check (off by default), GitHub and overseer.ae links. Crisp on 4K screens.
