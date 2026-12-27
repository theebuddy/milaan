"""Reads invoices with patterns and no AI. Written by looking at designs A, B and C only.
It costs nothing and gives the AI reader something honest to beat."""
import re
from datetime import datetime

from milaan.document import Document
from milaan.model import Line, Reading

GST = r"\d{2}[A-Z]{5}\d{4}[A-Z]\d[A-Z][A-Z0-9]"
MONEY = r"(-?[\d,]+\.\d{2})"


def find(pattern, text):
    match = re.search(pattern, text, re.M)
    return match.group(1).strip() if match else None


def iso(text):
    for style in ("%d-%m-%Y", "%d-%b-%y", "%d %B %Y"):
        try:
            return datetime.strptime(text or "", style).date().isoformat()
        except ValueError:
            pass
    return None


def read(doc: Document) -> Reading:
    text = doc.visible_text
    gst = re.findall(GST, text)
    lines = [Line(description=d, hsn=h, quantity=q, rate=r, amount=a) for d, h, q, r, a in
             re.findall(rf"^(.+?) (\d{{4}}) ([\d,]+) {MONEY} {MONEY}$", text, re.M)]
    # Design A and B label their values; design C puts three labels on one line and the values below.
    row = re.search(r"^Bill number Bill date Your order\n(\S+) (\d+ \w+ \d{4}) (\S+)$", text, re.M)
    boxed = re.search(r"(\S+) (\d{1,2}-[A-Z][a-z]{2}-\d{2})$", text, re.M)
    invoice = find(r"Invoice No: (\S+)", text) or (row and row[1]) or (boxed and boxed[1])
    day = find(r"Invoice Date: (\S+)", text) or (row and row[2]) or (boxed and boxed[2])
    name = find(r"^(?:Tax Invoice\n)?(?:Invoice No\. Dated\n)?(.+?)(?: TAX INVOICE| INVOICE| Invoice No\. Dated)?$", text)
    return Reading(
        supplier_name=name, supplier_gstin=gst[0] if gst else None, buyer_gstin=gst[1] if len(gst) > 1 else None,
        invoice_number=invoice or None, invoice_date=iso(day), po_number=find(r"(PO-\d+)", text), lines=lines,
        taxable_value=find(rf"^(?:Taxable [Vv]alue|Subtotal) {MONEY}$", text),
        cgst=find(rf"^(?:Output )?CGST {MONEY}$", text), sgst=find(rf"^(?:Output )?SGST {MONEY}$", text), igst=find(rf"^(?:Output )?IGST {MONEY}$", text),
        total=find(rf"^(?:Total|Total \(Rs\.\)|Amount due)(?: INR)? {MONEY}$", text),
        bank_account=find(r"(?:A/c No\.?:|Account) (\d{9,18})", text), ifsc=find(r"\b([A-Z]{4}0\d{6})\b", text), text_aimed_at_software=None)
