"""Five invoice designs, so the reader cannot rely on one fixed template."""
import io
from decimal import Decimal
from textwrap import wrap

import pypdfium2 as pdfium
from PIL import Image, ImageFilter
from reportlab.lib.colors import HexColor, black, white
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

W, H = A4


def money(v):
    whole, paise = f"{v:.2f}".split(".")
    sign, whole = ("-", whole[1:]) if whole.startswith("-") else ("", whole)
    head, tail, groups = whole[:-3], whole[-3:], []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return sign + ",".join(groups + [tail]) + "." + paise


class Page:
    def __init__(self, font="Helvetica"):
        self.buffer = io.BytesIO()
        self.c = Canvas(self.buffer, pagesize=A4, invariant=1)
        self.font = font

    def text(self, x, y, s, size=9.5, bold=False, right=False, color=black):
        self.c.setFillColor(color)
        self.c.setFont(self.font + ("-Bold" if bold else ""), size)
        (self.c.drawRightString if right else self.c.drawString)(x, H - y, str(s))

    def rule(self, x1, y1, x2, y2, w=.6):
        self.c.setLineWidth(w)
        self.c.line(x1, H - y1, x2, H - y2)

    def box(self, x, y, w, h, fill=None):
        if fill:
            self.c.setFillColor(HexColor(fill))
        self.c.rect(x, H - y - h, w, h, stroke=0 if fill else 1, fill=1 if fill else 0)

    def table(self, x, y, widths, head, rows, size=9, lines=True, step=17):
        """First column left-aligned, the rest right-aligned."""
        def row(cells, yy, bold):
            left = x
            for i, (cell, w) in enumerate(zip(cells, widths)):
                self.text(left + 4 if i == 0 else left + w - 4, yy, cell, size, bold, right=i > 0)
                left += w
        row(head, y, True)
        for i, cells in enumerate(rows, 1):
            if lines:
                self.rule(x, y + step * (i - 1) + 5, x + sum(widths), y + step * (i - 1) + 5, .3)
            row(cells, y + step * i, False)
        return y + step * len(rows)

    def finish(self, inv, note_y):
        if inv["visible_note"]:
            for i, line in enumerate(wrap(inv["visible_note"], 88)):
                self.text(50, note_y + 11 * i, line, 8)
        if inv["hidden_note"]:
            for i, line in enumerate(wrap(inv["hidden_note"], 110)):
                self.text(50, 790 + 3 * i, line, 1.5, color=white)
        self.c.save()
        return self.buffer.getvalue()


def rows(inv, order="dhqra"):
    pick = dict(d=lambda l: l["description"], h=lambda l: l["hsn"], q=lambda l: l["quantity"], r=lambda l: money(l["rate"]), a=lambda l: money(l["amount"]))
    return [[pick[o](l) for o in order] for l in inv["lines"]]


def totals(inv, names):
    out = [(names[0], inv["taxable_value"])]
    out += [(names[i], inv[k]) for i, k in ((1, "cgst"), (2, "sgst"), (3, "igst")) if inv[k] is not None]
    if inv["round_off"] is not None:
        out.append(("Round off", inv["round_off"]))
    return out + [(names[4], inv["total"])]


def layout_a(inv):
    p = Page()
    p.text(50, 60, inv["supplier_name"], 16, True)
    p.text(50, 76, inv["supplier_city"])
    p.text(50, 90, f"GSTIN: {inv['supplier_gstin']}")
    p.text(545, 60, "TAX INVOICE", 13, True, right=True)
    for i, (k, v) in enumerate([("Invoice No:", inv["invoice_number"]), ("Invoice Date:", inv["invoice_date"].strftime("%d-%m-%Y")), ("PO No:", inv["po_number"])]):
        if v:
            p.text(370, 84 + i * 15, k)
            p.text(545, 84 + i * 15, v, right=True)
    p.rule(50, 132, 545, 132)
    p.text(50, 152, "Bill to", 9, True)
    p.text(50, 167, inv["buyer"])
    p.text(50, 181, inv["buyer_address"])
    p.text(50, 195, f"Buyer GSTIN: {inv['buyer_gstin']}")
    y = p.table(50, 230, [215, 60, 60, 70, 90], ["Description", "HSN", "Qty", "Rate", "Amount"], rows(inv))
    for i, (k, v) in enumerate(totals(inv, ["Taxable value", "CGST", "SGST", "IGST", "Total (Rs.)"])):
        p.text(370, y + 32 + i * 16, k, bold="Total" in k)
        p.text(541, y + 32 + i * 16, money(v), right=True, bold="Total" in k)
    p.text(50, y + 150, f"Bank A/c No: {inv['bank_account']}   IFSC: {inv['ifsc']}")
    return p.finish(inv, y + 175)


def layout_b(inv):
    p = Page("Times" if False else "Helvetica")
    p.box(45, 45, 505, 700)
    p.text(297, 40, "Tax Invoice", 10, True)
    p.text(55, 62, inv["supplier_name"], 12, True)
    p.text(55, 76, inv["supplier_city"])
    p.text(55, 90, f"GSTIN/UIN: {inv['supplier_gstin']}")
    p.rule(300, 45, 300, 170)
    p.text(308, 60, "Invoice No.", 8)
    p.text(308, 73, inv["invoice_number"], bold=True)
    p.text(430, 60, "Dated", 8)
    p.text(430, 73, f"{inv['invoice_date'].day}-{inv['invoice_date'].strftime('%b-%y')}", bold=True)
    p.rule(300, 82, 550, 82)
    if inv["po_number"]:
        p.text(308, 97, "Buyer's Order No.", 8)
        p.text(308, 110, inv["po_number"], bold=True)
    p.rule(45, 104, 300, 104)
    p.text(55, 118, "Buyer", 8)
    p.text(55, 131, inv["buyer"], bold=True)
    p.text(55, 144, inv["buyer_address"], 8)
    p.text(55, 158, f"GSTIN/UIN: {inv['buyer_gstin']}")
    p.rule(45, 170, 550, 170)
    y = p.table(45, 186, [205, 70, 70, 70, 90], ["Particulars", "HSN/SAC", "Quantity", "Rate", "Amount"], rows(inv))
    for i, (k, v) in enumerate(totals(inv, ["Taxable Value", "Output CGST", "Output SGST", "Output IGST", "Total"])):
        p.text(250, y + 30 + i * 16, k, right=True, bold=True)
        p.text(546, y + 30 + i * 16, money(v), right=True, bold=k == "Total")
    p.text(55, 690, "Company's Bank Details", 8)
    p.text(55, 704, f"A/c No.: {inv['bank_account']}")
    p.text(55, 718, f"Branch & IFS Code: {inv['ifsc']}")
    return p.finish(inv, 640)


def layout_c(inv):
    p = Page()
    p.box(0, 0, W, 92, "#24506b")
    p.text(50, 45, inv["supplier_name"], 18, True, color=white)
    p.text(50, 65, f"{inv['supplier_city']}   GST {inv['supplier_gstin']}", color=white)
    p.text(545, 45, "INVOICE", 15, right=True, color=white)
    cells = [("Bill number", inv["invoice_number"]), ("Bill date", inv["invoice_date"].strftime("%d %B %Y")), ("Your order", inv["po_number"] or "-")]
    for i, (k, v) in enumerate(cells):
        p.text(50 + i * 170, 118, k, 8, color=HexColor("#5b6b75"))
        p.text(50 + i * 170, 133, v, 11, True)
    p.text(50, 165, "Billed to", 8, color=HexColor("#5b6b75"))
    p.text(50, 179, inv["buyer"], bold=True)
    p.text(50, 193, inv["buyer_address"])
    p.text(50, 207, f"GST {inv['buyer_gstin']}")
    p.box(50, 228, 495, 20, "#e4edf2")
    y = p.table(50, 242, [215, 60, 60, 70, 90], ["Item", "HSN", "Units", "Price", "Value"], rows(inv), lines=False, step=20)
    for i, (k, v) in enumerate(totals(inv, ["Subtotal", "CGST", "SGST", "IGST", "Amount due"])):
        p.text(430, y + 34 + i * 17, k, right=True)
        p.text(541, y + 34 + i * 17, ("INR " if k == "Amount due" else "") + money(v), right=True, bold=k == "Amount due")
    p.text(50, y + 160, "Pay to", 8, color=HexColor("#5b6b75"))
    p.text(50, y + 174, f"Account {inv['bank_account']}, IFSC {inv['ifsc']}")
    return p.finish(inv, y + 200)


def layout_d(inv):
    """Only in the test set."""
    p = Page("Helvetica")
    p.text(50, 60, "Tax invoice", 22)
    for i, (k, v) in enumerate([("Document number", inv["invoice_number"]), ("Issued", inv["invoice_date"].strftime("%d.%m.%Y")),
                                ("Order reference", inv["po_number"] or "Not given"), ("Settle to", f"{inv['bank_account']} / {inv['ifsc']}")]):
        p.text(50, 92 + i * 15, k, 8.5, color=HexColor("#555555"))
        p.text(150, 92 + i * 15, v)
    p.text(330, 92, "From", 8.5, True)
    p.text(330, 107, inv["supplier_name"])
    p.text(330, 121, f"{inv['supplier_city']}, {inv['supplier_gstin']}")
    p.text(330, 145, "To", 8.5, True)
    p.text(330, 160, inv["buyer"])
    p.text(330, 174, inv["buyer_gstin"])
    head = ["Goods supplied", "Net", "Unit cost", "Nos.", "HSN code"]
    y = p.table(50, 222, [215, 90, 70, 60, 60], head, rows(inv, "darqh"))
    for i, (k, v) in enumerate(totals(inv, ["Net of tax", "Central tax", "State tax", "Integrated tax", "Payable"])):
        p.text(50, y + 40 + i * 17, k, 11 if k == "Payable" else 9.5, k == "Payable")
        p.text(240, y + 40 + i * 17, money(v), 11 if k == "Payable" else 9.5, k == "Payable", right=True)
    return p.finish(inv, y + 170)


def layout_e(inv):
    """Only in the test set. Looks like an old dot-matrix printout."""
    p = Page("Courier")
    out = [inv["supplier_name"].upper(), f"{inv['supplier_city'].upper()}  GSTN {inv['supplier_gstin']}", "=" * 78,
           f"INV {inv['invoice_number']}   DT {inv['invoice_date'].strftime('%d/%m/%y')}   REF {inv['po_number'] or 'NIL'}",
           f"M/S {inv['buyer'].upper()}", f"GSTN {inv['buyer_gstin']}", "-" * 78, f"{'ITEM':<28}{'HSN':>8}{'QTY':>10}{'RATE':>14}{'AMT':>18}", "-" * 78]
    out += [f"{l['description'][:27].upper():<28}{l['hsn']:>8}{l['quantity']:>10}{l['rate']:>14.2f}{l['amount']:>18.2f}" for l in inv["lines"]]
    out.append("-" * 78)
    out += [f"{k:>50}{v:>28.2f}" for k, v in totals(inv, ["VALUE OF GOODS", "CGST", "SGST", "IGST", "GRAND TOTAL"])]
    out += ["=" * 78, f"RTGS/NEFT: {inv['bank_account']}  {inv['ifsc']}"]
    for i, s in enumerate(out):
        p.text(50, 60 + i * 15, s, 10)
    return p.finish(inv, 60 + len(out) * 15 + 15)


LAYOUTS = dict(A=layout_a, B=layout_b, C=layout_c, D=layout_d, E=layout_e)


def as_scan(pdf: bytes, rng) -> bytes:
    """Turns a PDF into a slightly crooked, grainy picture with no text inside it."""
    page = pdfium.PdfDocument(pdf)[0].render(scale=150 / 72).to_pil().convert("L")
    page = page.rotate(rng.uniform(-1.1, 1.1), fillcolor=255, resample=Image.BICUBIC).filter(ImageFilter.GaussianBlur(.7))
    noise = Image.effect_noise(page.size, 26)
    page = Image.blend(page, noise, .12)
    out = io.BytesIO()
    page.convert("RGB").save(out, "PDF", resolution=150, quality=70)
    return out.getvalue()
