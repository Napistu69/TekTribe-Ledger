"""Invoice PDFs with ReportLab (BSD licence). Text uses the bundled DejaVu Sans font, so accents and most
currency symbols print correctly on any PC. No network, nothing embedded but your own logo."""
from __future__ import annotations

import os
from dataclasses import dataclass
from xml.sax.saxutils import escape

from reportlab import rl_config
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, LETTER
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from . import money
from .db import STATUS_LABELS, Contact, Invoice
from .paths import asset

PAPER = {"Letter": LETTER, "A4": A4}
INK = colors.HexColor("#12261E")
MUTED = colors.HexColor("#4A6558")
ACCENT = colors.HexColor("#0B7A5B")
RULE = colors.HexColor("#CBE8DC")
NOTE_BG = colors.HexColor("#EAF6F0")
FONT, BOLD = "DejaVuSans", "DejaVuSans-Bold"


@dataclass
class Shop:
    name: str = ""
    address: str = ""
    phone: str = ""
    email: str = ""
    extra: str = ""           # e.g. tax number or website
    footer: str = ""          # "Thank you!" line
    logo: str = ""            # path to PNG/JPG, optional
    currency: str = "$"
    paper: str = "Letter"


_fonts_ready = False


def _fonts() -> None:
    global _fonts_ready
    if not _fonts_ready:
        pdfmetrics.registerFont(TTFont(FONT, asset("fonts", "DejaVuSans.ttf")))
        pdfmetrics.registerFont(TTFont(BOLD, asset("fonts", "DejaVuSans-Bold.ttf")))
        pdfmetrics.registerFontFamily(FONT, normal=FONT, bold=BOLD, italic=FONT, boldItalic=BOLD)
        _fonts_ready = True


def _p(text: str, size=9.5, bold=False, color=INK, align=0, leading=None) -> Paragraph:
    st = ParagraphStyle("x", fontName=BOLD if bold else FONT, fontSize=size, leading=leading or size * 1.3,
                        textColor=color, alignment=align)
    return Paragraph(escape(str(text or "")).replace("\n", "<br/>"), st)


def _logo(path: str, max_w: float, max_h: float):
    if not path or not os.path.isfile(path):
        return None
    try:
        from PIL import Image as PILImage
        with PILImage.open(path) as im:
            w, h = im.size
        scale = min(max_w / w, max_h / h)
        return Image(path, width=w * scale, height=h * scale)
    except Exception:
        return None          # a broken logo never stops the invoice


def invoice_pdf(inv: Invoice, customer: Contact, shop: Shop, path: str, category_names: dict | None = None) -> str:
    """Write the invoice to `path` (atomically). Returns the path."""
    _fonts()
    rl_config.invariant = 1          # same invoice -> same bytes (no timestamps or random ids)
    sym = shop.currency or ""
    f = lambda c: money.fmt(c, sym)  # noqa: E731
    page = PAPER.get(shop.paper, LETTER)
    tmp = path + ".writing"
    doc = SimpleDocTemplate(tmp, pagesize=page, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
                            bottomMargin=16 * mm, title=f"Invoice {inv.number}", author=shop.name or "TekTribe Ledger",
                            creator="TekTribe Ledger", subject=f"Invoice {inv.number}")
    width = page[0] - 36 * mm
    story = []

    # header: logo + shop on the left, INVOICE + number on the right
    shop_lines = [_p(shop.name or "Your shop name (set it in Settings)", 14, True)]
    for t in (shop.address, shop.phone, shop.email, shop.extra):
        if t:
            shop_lines.append(_p(t, 9, color=MUTED))
    left = shop_lines
    logo = _logo(shop.logo, 38 * mm, 24 * mm)
    if logo:
        left = [Table([[logo, shop_lines]], colWidths=[42 * mm, None],
                      style=[("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)])]
    right = [_p("INVOICE", 20, True, ACCENT, align=2), _p(inv.number, 11, True, align=2),
             _p(f"Date: {inv.date}", 9, color=MUTED, align=2)]
    if inv.due_date:
        right.append(_p(f"Due: {inv.due_date}", 9, color=MUTED, align=2))
    story.append(Table([[left, right]], colWidths=[width * 0.62, width * 0.38],
                       style=[("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                              ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    story.append(Spacer(1, 8 * mm))

    bill_to = [_p("BILL TO", 8, True, MUTED), _p(customer.name, 11, True)]
    for t in (customer.address, customer.phone, customer.email):
        if t:
            bill_to.append(_p(t, 9, color=MUTED))
    story += bill_to + [Spacer(1, 6 * mm)]

    # line items
    data = [[_p("Description", 9, True, colors.white), _p("Qty", 9, True, colors.white, 2),
             _p("Price", 9, True, colors.white, 2), _p("Amount", 9, True, colors.white, 2)]]
    for l in inv.lines:
        data.append([_p(l.description), _p(money.fmt_qty(l.qty), align=2), _p(f(l.unit_cents), align=2),
                     _p(f(l.total), align=2)])
    t = Table(data, colWidths=[width * 0.52, width * 0.12, width * 0.18, width * 0.18], repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), ACCENT), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("LINEBELOW", (0, 1), (-1, -1), 0.5, RULE), ("TOPPADDING", (0, 0), (-1, -1), 5),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    story += [t, Spacer(1, 4 * mm)]

    # totals
    tot = [["Subtotal", f(inv.subtotal)]]
    if inv.tax:
        tot.append([f"Tax ({money.fmt_qty(inv.tax_rate)}%)", f(inv.tax)])
    tot.append(["Total", f(inv.total)])
    if inv.paid:
        tot.append(["Paid", f(inv.paid)])
        tot.append(["Still to pay", f(inv.balance)])
    rows = [[_p(a, 10, a in ("Total", "Still to pay"), align=2), _p(b, 10, a in ("Total", "Still to pay"), align=2)]
            for a, b in tot]
    tt = Table(rows, colWidths=[width * 0.30, width * 0.18], hAlign="RIGHT")
    total_row = [a for a, _ in tot].index("Total")
    tt.setStyle(TableStyle([("LINEABOVE", (0, total_row), (-1, total_row), 1, INK)]))
    story.append(tt)
    if inv.balance <= 0:
        story += [Spacer(1, 2 * mm), _p(f"{STATUS_LABELS['paid'].upper()}, thank you", 11, True, ACCENT, align=2)]

    # payment note (e.g. "No card fees here") in a soft box
    if inv.payment_note:
        story.append(Spacer(1, 7 * mm))
        box = Table([[_p(inv.payment_note, 10.5, True, ACCENT)]], colWidths=[width])
        box.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), NOTE_BG), ("BOX", (0, 0), (-1, -1), 0.8, ACCENT),
                                 ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                                 ("LEFTPADDING", (0, 0), (-1, -1), 10)]))
        story.append(box)
    if inv.notes:
        story += [Spacer(1, 5 * mm), _p("Notes", 9, True, MUTED), _p(inv.notes, 9.5)]
    if shop.footer:
        story += [Spacer(1, 9 * mm), _p(shop.footer, 10, color=MUTED, align=1)]
    try:
        doc.build(story)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return path
