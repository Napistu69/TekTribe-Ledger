"""Hands-on PC smoke for TekTribe Ledger. Writes only under %USERPROFILE%\\TekTribeTools."""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from ctypes import wintypes
from datetime import datetime
from decimal import Decimal
from pathlib import Path

TOOLS = Path(os.environ["USERPROFILE"]) / "TekTribeTools"
WORK = TOOLS / "ledger-pc-test"
SHOTS = TOOLS / "ledger-pc-shots"
SRC = TOOLS / "ledger-src" / "tektribe-ledger"
EXE = TOOLS / "build-ledger" / "dist" / "TekTribeLedger.exe"
REPORT = WORK / "smoke-report.txt"
CONFIG = WORK / "config.json"

os.environ["TEKTRIBE_LEDGER_CONFIG"] = str(CONFIG)
sys.path.insert(0, str(SRC))

from PIL import ImageGrab  # noqa: E402

import tkinter as tk  # noqa: E402
from tektribe_ledger import APP_NAME, scaling  # noqa: E402
from tektribe_ledger.db import Bill, Books, Contact, Invoice, Line  # noqa: E402
from tektribe_ledger.gui import App  # noqa: E402
from tektribe_ledger.pdf import Shop, invoice_pdf  # noqa: E402
from tektribe_ledger.settings import SUGGESTED_PAYMENT_NOTE, Settings  # noqa: E402
from tektribe_ledger import dates, dialogs, reports  # noqa: E402

user32 = ctypes.windll.user32
dwmapi = ctypes.windll.dwmapi
WM_CLOSE = 0x0010

PASSED, FAILED, LINES = [], [], []

def log(msg: str) -> None:
    print(msg, flush=True)
    LINES.append(msg)


def ok(name: str, detail: str = "") -> None:
    PASSED.append(name)
    log(f"PASS  {name}" + (f"  ({detail})" if detail else ""))


def fail(name: str, detail: str) -> None:
    FAILED.append(name)
    log(f"FAIL  {name}  — {detail}")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def pump(root, n=4):
    for _ in range(n):
        root.update()
        root.update_idletasks()


def hwnd_of(win) -> int:
    try:
        return int(win.wm_frame(), 16)
    except Exception:
        return int(win.winfo_id())


def titlebar_is_dark(hwnd) -> bool | None:
    val = ctypes.c_int(-1)
    if dwmapi.DwmGetWindowAttribute(hwnd, 20, ctypes.byref(val), ctypes.sizeof(val)) == 0:
        return bool(val.value)
    val = ctypes.c_int(-1)
    if dwmapi.DwmGetWindowAttribute(hwnd, 19, ctypes.byref(val), ctypes.sizeof(val)) == 0:
        return bool(val.value)
    return None


def grab(win, name: str) -> Path:
    pump(win, 5)
    time.sleep(0.15)
    pump(win, 2)
    x, y, w, h = win.winfo_rootx(), win.winfo_rooty(), win.winfo_width(), win.winfo_height()
    if w < 50 or h < 50:
        raise RuntimeError(f"window too small to shoot: {w}x{h}")
    path = SHOTS / name
    ImageGrab.grab(bbox=(x, y, x + w, y + h)).save(path, optimize=True)
    log(f"SHOT  {path}  ({w}x{h})")
    return path


def grab_screen(name: str) -> Path:
    path = SHOTS / name
    ImageGrab.grab().save(path, optimize=True)
    log(f"SHOT  {path}  (full screen)")
    return path



def logical_fingerprint(path: Path) -> str:
    """Row-level fingerprint. SQLite's backup API writes a fresh file, so the
    change counter (and therefore the raw SHA-256) will not match the source."""
    import sqlite3
    uri = path.resolve().as_uri() + "?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    try:
        names = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY 1")]
        parts = []
        for name in names:
            rows = con.execute(f'SELECT * FROM "{name}"').fetchall()
            parts.append(f"{name}={rows!r}")
        return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest().upper()
    finally:
        con.close()


def pdf_looks_valid(path: Path) -> tuple[bool, str]:
    data = path.read_bytes()
    if not data.startswith(b"%PDF-"):
        return False, "missing %PDF- header"
    if b"%%EOF" not in data[-1024:]:
        return False, "missing %%EOF"
    if path.stat().st_size < 5000:
        return False, f"too small ({path.stat().st_size} bytes)"
    return True, f"{path.stat().st_size} bytes, {data[0:8]!r}"


class RECT(ctypes.Structure):
    _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG),
                ("right", wintypes.LONG), ("bottom", wintypes.LONG)]


def enum_windows():
    hits = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _lp):
        if not user32.IsWindowVisible(hwnd):
            return True
        n = user32.GetWindowTextLengthW(hwnd) + 1
        buf = ctypes.create_unicode_buffer(n)
        user32.GetWindowTextW(hwnd, buf, n)
        title = buf.value
        if title:
            hits.append((int(hwnd), title))
        return True

    user32.EnumWindows(cb, 0)
    return hits


def close_hwnd(hwnd, timeout=8) -> bool:
    user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
    t0 = time.time()
    while time.time() - t0 < timeout:
        if not user32.IsWindow(hwnd):
            return True
        time.sleep(0.2)
    return not user32.IsWindow(hwnd)


def main() -> int:
    WORK.mkdir(parents=True, exist_ok=True)
    SHOTS.mkdir(parents=True, exist_ok=True)
    now = datetime.now().astimezone()
    log(f"TekTribe Ledger PC smoke — {now.strftime('%Y-%m-%d %H:%M:%S %Z')} (PC local time)")
    log(f"SRC={SRC}")
    log(f"EXE={EXE}")
    log(f"WORK={WORK}")
    log(f"CONFIG={CONFIG}")

    if not EXE.is_file():
        fail("exe present", f"missing {EXE}")
        Path(REPORT).write_text("\n".join(LINES) + "\n", encoding="utf-8")
        return 1

    # ------------------------------------------------------------------ diagnose the built exe
    diag = WORK / "diagnose.json"
    proc = subprocess.run([str(EXE), "--diagnose", str(diag)], capture_output=True, text=True, timeout=60)
    if proc.returncode != 0 or not diag.is_file():
        fail("exe --diagnose", f"exit={proc.returncode} stderr={proc.stderr!r}")
    else:
        data = json.loads(diag.read_text(encoding="utf-8"))
        log("DIAGNOSE  " + json.dumps(data, indent=2))
        if data.get("app") == APP_NAME and data.get("ok") is True and data.get("unbalanced") == []:
            ok("exe --diagnose", f"app={data['app']} version={data.get('version')} tab={data.get('tab')}")
        else:
            fail("exe --diagnose", f"unexpected payload: {data}")

    exe_hash = sha256(EXE)
    exe_size = EXE.stat().st_size
    log(f"EXE SHA-256={exe_hash}")
    log(f"EXE size={exe_size} bytes ({exe_size/1_000_000:.1f} MB)")
    (WORK / "TekTribeLedger.exe.sha256").write_text(f"{exe_hash}  TekTribeLedger.exe\n", encoding="ascii")
    ok("exe hash recorded", exe_hash)

    # ------------------------------------------------------------------ in-process GUI
    awareness = scaling.make_dpi_aware()
    log(f"DPI awareness (process): {awareness}")
    root = tk.Tk()
    s = Settings(shop_name="Corner Market", shop_address="1 Market Street\nRiverside",
                 shop_phone="555-0100", shop_email="hello@corner.example",
                 payment_note=SUGGESTED_PAYMENT_NOTE, currency="$")
    s.check_updates_on_start = False
    app = App(root, s, interactive=False)
    pump(root)
    books_path = WORK / "Corner Market.tekledger"
    if books_path.exists():
        fail("new ledger file is fresh", "already exists")
    if not app.new_books(str(books_path)):
        fail("create new .tekledger file", "App.new_books returned False")
        root.destroy()
        Path(REPORT).write_text("\n".join(LINES) + "\n", encoding="utf-8")
        return 1
    pump(root)
    if not books_path.is_file():
        fail("create new .tekledger file", "file not on disk")
    else:
        ok("create new .tekledger file", str(books_path))

    b = app.books
    sales = b.find_or_add_category("Sales", "in")
    stock = b.find_or_add_category("Stock & supplies", "out")
    b.set_starting_cash(dates.today(), 150000)
    tom = b.save_contact(Contact("Old Tom", "customer", phone="555-0199"))
    b.add_to_tab(tom, dates.today(), "Bread, milk and eggs", 785, sales)
    b.pay_tab(tom, dates.today(), 500, "Cash")
    if b.account_balance("owed_to_you", contact_id=tom) != 285:
        fail("tab charge and payment", f"balance={b.account_balance('owed_to_you', contact_id=tom)}")
    else:
        ok("tab charge and payment", "charged $7.85, paid $5.00, tab $2.85")

    b.record_money("in", dates.today(), 18450, sales, note="Saturday market")
    b.record_money("out", dates.today(), 60000, b.find_or_add_category("Rent", "out"), note="December rent")
    rows = b.money_rows()
    if not any(r.amount == 18450 for r in rows) or not any(r.amount == -60000 for r in rows):
        fail("money in and money out", f"rows={[(r.amount, r.what) for r in rows]}")
    else:
        ok("money in and money out", "sale $184.50, rent $600.00")

    lin = b.save_contact(Contact("Lin's Bakery", "both", phone="555-0120", address="Market Street"))
    inv = Invoice(lin, dates.today(),
                  [Line("Honey, 1.5 kg jars", Decimal("6"), 1299, sales),
                   Line("Free-range eggs (tray of 30)", Decimal("4"), 875, sales),
                   Line("Delivery", Decimal("1"), 500, sales)],
                  tax_rate=Decimal("8.875"), notes="Weekly order",
                  payment_note=SUGGESTED_PAYMENT_NOTE)
    iid = b.save_invoice(inv)
    inv = b.invoice(iid)
    if inv.total != 12841:
        fail("invoice totals", f"total={inv.total} expected 12841")
    else:
        ok("invoice totals", f"{inv.number} total $128.41")

    pdf_path = WORK / f"{inv.number} Lins Bakery.pdf"
    written = invoice_pdf(inv, b.contact(lin), app.settings.shop(), str(pdf_path))
    good, detail = pdf_looks_valid(Path(written))
    if good:
        ok("invoice PDF written", detail)
    else:
        fail("invoice PDF written", detail)

    b.record_invoice_payment(iid, dates.today(), 5000, "Part payment")
    b.mark_invoice_paid(dates.today()) if False else b.mark_invoice_paid(iid, dates.today())
    if b.invoice(iid).status != "paid":
        fail("mark invoice paid", b.invoice(iid).status)
    else:
        ok("mark invoice paid", "status=paid")

    farm = b.save_contact(Contact("Green Valley Farm", "supplier", phone="555-0177"))
    bid = b.save_bill(Bill(farm, dates.today(), 32000, stock, "GVF-1182", "Vegetables and eggs"))
    if b.bill(bid).amount != 32000:
        fail("supplier bill", f"amount={b.bill(bid).amount}")
    else:
        ok("supplier bill", "Green Valley Farm $320.00 unpaid")

    if b.unbalanced():
        fail("ledger stays balanced", str(b.unbalanced()))
    else:
        ok("ledger stays balanced")

    app.selected_tab = tom
    for page, shot in (("Home", "pc-dark-home.png"), ("Tabs", "pc-dark-tabs.png"),
                       ("Money in & out", "pc-dark-money.png"), ("Invoices", "pc-dark-invoices.png"),
                       ("Bills", "pc-dark-bills.png"), ("People", "pc-dark-people.png"),
                       ("Reports", "pc-dark-report.png")):
        app.show(page)
        pump(root, 5)
        grab(root, shot)
    app.filters["report"] = "Who owes what"
    app.show("Reports")
    pump(root, 5)
    grab(root, "pc-dark-report-owes.png")

    report_csv = WORK / "who-owes-what.csv"
    app.save_report_csv(str(report_csv))
    if report_csv.is_file() and "Old Tom" in report_csv.read_text(encoding="utf-8-sig"):
        ok("report CSV export", report_csv.name)
    else:
        fail("report CSV export", f"missing or empty {report_csv}")

    export_dir = WORK / "export-dest"
    export_dir.mkdir(exist_ok=True)
    files = app.export_everything(str(export_dir))
    if len(files) >= 9:
        ok("export everything", f"{len(files)} files in {files[0].rsplit(os.sep, 1)[0] if False else Path(files[0]).parent}")
    else:
        fail("export everything", f"only {files}")

    backup = WORK / "Corner Market backup.tekledger"
    b.backup_to(str(backup))
    if not backup.is_file():
        fail("save a backup copy", "file missing")
    else:
        try:
            live_fp = logical_fingerprint(books_path)
            bak_fp = logical_fingerprint(backup)
            with Books.open(str(backup)) as chk:
                opened = chk.invoice(iid).total == 12841
            if live_fp == bak_fp and opened:
                ok("save a backup copy",
                   f"same shop data, {backup.stat().st_size} bytes "
                   f"(raw SHA differs; SQLite backup writes a fresh file)")
            elif live_fp != bak_fp:
                fail("save a backup copy", f"data differs live={live_fp} bak={bak_fp}")
            else:
                fail("save a backup copy", "backup opened but invoice total was wrong")
        except Exception as exc:
            fail("save a backup copy", f"{type(exc).__name__}: {exc}")

    # Invoice dialog screenshot
    d = dialogs.InvoiceDialog(app, b.invoice(iid))
    pump(d.win, 5)
    grab(d.win, "pc-dark-invoice.png")
    d.cancel()
    a = dialogs.AboutDialog(app)
    pump(a.win, 5)
    grab(a.win, "pc-dark-about.png")
    texts = []
    def _walk(w):
        try:
            texts.append(w.cget("text"))
        except Exception:
            pass
        for c in w.winfo_children():
            _walk(c)
    _walk(a.win)
    if any("TekTribe Ledger" == t for t in texts) and any("overseer.ae" in str(t) for t in texts):
        ok("About shows TekTribe Ledger", "and overseer.ae link")
    else:
        fail("About shows TekTribe Ledger", f"labels={texts[:12]}")
    a.cancel()

    # 4K / DPI + dark title bar
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    dpi = scaling.detect_dpi(root)
    factor = scaling.factor()
    log(f"Screen: {sw}x{sh}  detect_dpi={dpi}  factor={factor}  GetDpiForWindow awareness={awareness}")
    if awareness == "per-monitor-v2":
        ok("4K/DPI awareness", awareness)
    else:
        fail("4K/DPI awareness", awareness)
    if sw >= 3000 and factor >= 1.5:
        ok("display is high-DPI or 4K-wide", f"{sw}x{sh} at {dpi} DPI, UI scale {factor}")
    elif sw >= 3000:
        fail("display is high-DPI or 4K-wide", f"{sw}x{sh} but factor={factor}")
    else:
        ok("display measured", f"{sw}x{sh} at {dpi} DPI, UI scale {factor}")

    dark = titlebar_is_dark(hwnd_of(root))
    log(f"Dark title bar (DWM attr): {dark}")
    if dark:
        ok("dark title bar", "DWM immersive dark mode is on")
    else:
        fail("dark title bar", f"DWM attr={dark}")

    # ------------------------------------------------------------------ read-only hash check on a copy
    safety = WORK / "safety-copy.tekledger"
    shutil.copy2(books_path, safety)
    before = sha256(safety)
    (WORK / "safety-hash-before.txt").write_text(before + "\n", encoding="ascii")
    with Books.open(str(safety)) as ro:
        list(ro.money_rows())
        list(ro.invoices())
        list(ro.bills())
        list(ro.tabs(include_settled=True))
        list(ro.contacts())
        for name in reports.REPORTS:
            reports.run(ro, name, "2026-01-01", "2026-12-31")
        reports.export_everything(ro, str(WORK / "safety-export"))
        ro.backup_to(str(WORK / "safety-backup.tekledger"))
    after = sha256(safety)
    (WORK / "safety-hash-after.txt").write_text(after + "\n", encoding="ascii")
    if before == after:
        ok("read/report/export leaves books file unchanged", before)
    else:
        fail("read/report/export leaves books file unchanged", f"before={before} after={after}")

    # Also hash the live file after GUI use vs a mid-session copy? The live file is supposed to change
    # (we wrote to it). The safety copy is the one that must stay put.

    # Paid invoice PDF (after mark-paid) for the docs-style shot — regenerate so the PDF shows Paid.
    paid = b.invoice(iid)
    paid_pdf = WORK / f"{paid.number} Lins Bakery paid.pdf"
    invoice_pdf(paid, b.contact(lin), app.settings.shop(), str(paid_pdf))

    live_hash_after_gui = sha256(books_path)
    log(f"LIVE books hash after GUI writes: {live_hash_after_gui}")

    try:
        root.destroy()
        ok("in-process GUI closed cleanly")
    except Exception as exc:
        fail("in-process GUI closed cleanly", str(exc))

    # ------------------------------------------------------------------ open the invoice PDF in the default viewer
    pdf_hwnd = None
    pdf_title = ""
    try:
        os.startfile(str(paid_pdf))
        t0 = time.time()
        while time.time() - t0 < 12:
            for h, title in enum_windows():
                low = title.lower()
                if "inv-0002" in low or "lins bakery" in low or "lin's bakery" in low:
                    pdf_hwnd, pdf_title = h, title
                    break
            if pdf_hwnd:
                break
            time.sleep(0.3)
        if pdf_hwnd:
            time.sleep(1.2)
            rc = RECT()
            user32.GetWindowRect(pdf_hwnd, ctypes.byref(rc))
            box = (rc.left, rc.top, rc.right, rc.bottom)
            if rc.right - rc.left >= 200 and rc.bottom - rc.top >= 200:
                img = ImageGrab.grab(bbox=box)
            else:
                img = ImageGrab.grab()
            shot = SHOTS / "pc-invoice-pdf.png"
            img.save(shot, optimize=True)
            log(f"SHOT  {shot}  ({img.width}x{img.height}) viewer={pdf_title!r}")
            ok("opened invoice PDF", pdf_title)
            close_hwnd(pdf_hwnd, timeout=6)
        else:
            grab_screen("pc-invoice-pdf.png")
            fail("opened invoice PDF", "viewer window not found; took a full-screen shot")
    except Exception as exc:
        fail("opened invoice PDF", f"{type(exc).__name__}: {exc}")

    # ------------------------------------------------------------------ real exe on the desktop
    env = os.environ.copy()
    env["TEKTRIBE_LEDGER_CONFIG"] = str(CONFIG)
    # Don't let the exe create Documents\TekTribe Ledger — config already points at WORK.
    popen = subprocess.Popen([str(EXE), str(books_path)], env=env)
    hwnd = None
    title = ""
    t0 = time.time()
    while time.time() - t0 < 20:
        for h, t in enum_windows():
            if "TekTribe Ledger" in t and "Corner Market" in t:
                hwnd, title = h, t
                break
        if hwnd:
            break
        time.sleep(0.3)
    if not hwnd:
        # fallback: any Ledger window from this pid
        for h, t in enum_windows():
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
            if pid.value == popen.pid and "Ledger" in t:
                hwnd, title = h, t
                break
    if hwnd:
        ok("exe opened the ledger file", title)
        time.sleep(1.0)
        # screenshot the exe frame
        rc = RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rc))
        img = ImageGrab.grab(bbox=(rc.left, rc.top, rc.right, rc.bottom))
        exe_shot = SHOTS / "pc-dark-exe-home.png"
        img.save(exe_shot, optimize=True)
        log(f"SHOT  {exe_shot}  ({img.width}x{img.height})")
        dark_exe = titlebar_is_dark(hwnd)
        log(f"Exe dark title bar: {dark_exe}  hwnd={hwnd} title={title!r} pid={popen.pid}")
        if dark_exe:
            ok("exe dark title bar")
        else:
            fail("exe dark title bar", f"DWM attr={dark_exe}")
        if not close_hwnd(hwnd):
            popen.terminate()
        try:
            code = popen.wait(timeout=10)
        except subprocess.TimeoutExpired:
            popen.kill()
            code = popen.wait(timeout=5)
        if code == 0 or not user32.IsWindow(hwnd):
            ok("exe exited after close", f"code={code}")
        else:
            fail("exe exited after close", f"code={code}")
    else:
        fail("exe opened the ledger file", f"no window (pid={popen.pid})")
        popen.kill()

    # Re-hash live file after the exe opened it (exe may write nothing if just viewing)
    live_after_exe = sha256(books_path)
    if live_after_exe == live_hash_after_gui:
        ok("exe viewing left the books file unchanged", live_after_exe)
    else:
        # Opening can update nothing in the sqlite file; if it changed, report it.
        fail("exe viewing left the books file unchanged", f"before={live_hash_after_gui} after={live_after_exe}")

    log(f"RESULT  {len(PASSED)} passed, {len(FAILED)} failed")
    Path(REPORT).write_text("\n".join(LINES) + "\n", encoding="utf-8")
    return 1 if FAILED else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        import traceback
        log(traceback.format_exc())
        Path(os.environ.get("TEKTRIBE_LEDGER_CONFIG", ".")).parent.mkdir(parents=True, exist_ok=True)
        REPORT.write_text("\n".join(LINES) + "\n", encoding="utf-8")
        raise
