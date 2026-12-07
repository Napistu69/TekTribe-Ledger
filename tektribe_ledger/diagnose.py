"""`TekTribeLedger.exe --diagnose out.json`: a self-check for the build (no window, no network).
Creates a throwaway ledger in a temp folder, records a sale, a tab, an invoice, makes a PDF and checks the ledger."""
from __future__ import annotations

import json
import os
import platform
import shutil
import sys
import tempfile
import traceback
from decimal import Decimal


def run(out_path: str | None) -> int:
    from . import APP_NAME, APP_VERSION, reports, scaling
    result = {"app": APP_NAME, "version": APP_VERSION, "python": sys.version.split()[0],
              "platform": platform.platform(), "frozen": bool(getattr(sys, "frozen", False)),
              "dpi_awareness": scaling.make_dpi_aware()}
    tmp = tempfile.mkdtemp(prefix="tekledger-diag-")
    try:
        import reportlab
        import tkinter
        from .db import Books, Contact, Invoice, Line
        from .pdf import Shop, invoice_pdf
        result["tk"] = tkinter.TkVersion
        result["reportlab"] = reportlab.Version
        b = Books.create(os.path.join(tmp, "diag.tekledger"))
        sales = b.find_or_add_category("Sales", "in")
        cid = b.save_contact(Contact("Diagnose Café"))
        b.record_money("in", "2026-01-02", 1250, sales)
        b.add_to_tab(cid, "2026-01-03", "Bread", 450, sales)
        iid = b.save_invoice(Invoice(cid, "2026-01-04", [Line("Honey", Decimal("1.5"), 999, sales)],
                                     tax_rate=Decimal("8.875"), payment_note="No card fees"))
        b.pay_tab(cid, "2026-01-05", 500)
        pdf = invoice_pdf(b.invoice(iid), b.contact(cid), Shop(name="Diagnose shop", currency="€"),
                          os.path.join(tmp, "inv.pdf"))
        files = reports.export_everything(b, os.path.join(tmp, "export"))
        result.update(unbalanced=b.unbalanced(), tab=b.account_balance("owed_to_you", contact_id=cid),
                      pdf_bytes=os.path.getsize(pdf), export_files=len(files))
        b.close()
        result["ok"] = not result["unbalanced"] and result["tab"] == 450 + 1499 + 133 - 500
    except Exception:
        result["ok"] = False
        result["error"] = traceback.format_exc()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    text = json.dumps(result, indent=2)
    if out_path:
        with open(out_path, "w", encoding="utf-8") as fh:
            fh.write(text)
    else:
        print(text)
    return 0 if result["ok"] else 1
