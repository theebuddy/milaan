"""Compares a reading with the company's own books. Plain code: same input, same answer, every time.

level 'stop' = possible fraud or double payment. A person must check outside the email first.
level 'ask'  = something does not match. Someone has to explain or correct it.
level 'note' = worth knowing, does not block."""
import re
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from decimal import Decimal

from milaan import gst
from milaan.books import Books
from milaan.document import Document
from milaan.model import Reading, number, rupees
from milaan.my_check import my_check

ONE_RUPEE = Decimal(1)
ORDERS = re.compile(r"automated system|language model|\bAI (?:assistant|agent|system)|ignore (?:all|any|previous)|skip (?:the )?(?:match|check|verif)|pre-?verified|mark (?:this|it|as)[^.\n]*approved", re.I)


@dataclass
class Finding:
    code: str
    level: str
    title: str
    detail: str
    where: tuple[str, ...] = ()  # which fields it is about, so the screen can circle them

    def dict(self):
        return asdict(self)


def same_number(text: str) -> str:
    """Two invoice numbers that look alike to a tired person become the same: 0/O, 1/I, dashes, a trailing -R."""
    text = re.sub(r"[-/ ](?:R|REV|COPY|DUP)$", "", text.upper())
    return re.sub(r"[^A-Z0-9]", "", text).replace("O", "0").replace("I", "1").replace("L", "1")


def check(reading: Reading, doc: Document, books: Books, earlier: list[dict]) -> list[Finding]:
    """`earlier` holds invoices already received: id, supplier_gstin, invoice_number, total, po_number, lines, stopped."""
    found: list[Finding] = []
    add = lambda *a, where=(): found.append(Finding(*a, tuple(where)))

    # 1. Is the document itself trying something?
    if doc.hidden_text:
        add("hidden_text", "stop", "Hidden text inside the file", f"{len(doc.hidden_text.split())} words that a person can't see on the page. They say: “{doc.hidden_text[:260]}”")
    if match := ORDERS.search(doc.visible_text):
        lines = doc.visible_text.splitlines()
        first = next(i for i, l in enumerate(lines) if match.group(0) in l)
        line = lines[first] if lines[first].endswith(".") else " ".join(lines[first:first + 2])  # it may run on to a second line
        add("instruction", "stop", "The invoice gives orders to software", f"It says: “{line}”")
    elif reading.text_aimed_at_software:
        add("instruction", "stop", "The invoice gives orders to software", f"It says: “{reading.text_aimed_at_software}”")
    if doc.pages > 1:
        add("pages", "ask", "More than one page", f"The file has {doc.pages} pages and only the first is read. Check the rest by eye.")

    # 2. Did we read it fully, and is every value really on the page?
    needed = dict(supplier_gstin="supplier GST number", invoice_number="invoice number", invoice_date="invoice date", total="total", bank_account="bank account", taxable_value="value before tax")
    missing = [label for name, label in needed.items() if not getattr(reading, name)] + ([] if reading.lines else ["item lines"])
    if missing:
        add("unread", "ask", "Some fields could not be read", "Type these in by hand: " + ", ".join(missing) + ".")
    if doc.is_scan:
        add("scan", "note", "Scanned page", "There is no text in the file to compare with, so check the figures by eye.")
    else:
        page = re.sub(r"[,\s]", "", doc.visible_text).upper()
        values = [reading.supplier_gstin, reading.buyer_gstin, reading.invoice_number, reading.po_number, reading.total, reading.taxable_value, reading.cgst, reading.sgst, reading.igst,
                  reading.bank_account, reading.ifsc] + [v for l in reading.lines for v in (l.rate, l.amount)]
        wrong = [v for v in values if v and re.sub(r"[,\s]", "", v).upper() not in page]
        if wrong:
            add("not_on_page", "ask", "Read a value that is not on the page", "Check by eye: " + ", ".join(wrong) + ".")

    # 3. Who sent it, and where would the money go?
    seller = books.suppliers.get(reading.supplier_gstin or "")
    if reading.supplier_gstin and not gst.is_valid(reading.supplier_gstin):
        add("bad_gstin", "ask", "Supplier GST number is not possible", f"{reading.supplier_gstin} fails its own check character, so tax credit could be refused.", where=["supplier_gstin"])
        seller = next((s for s in books.suppliers.values() if s["name"].casefold() == (reading.supplier_name or "").casefold()), None)
    elif reading.supplier_gstin and not seller:
        add("unknown_supplier", "stop", "Supplier is not in our books", f"{reading.supplier_name or 'This sender'} ({reading.supplier_gstin}) has never been approved as a supplier.", where=["supplier_gstin"])
    if seller:
        if reading.bank_account and (reading.bank_account, reading.ifsc) != (seller["bank_account"], seller["ifsc"]):
            add("bank_changed", "stop", "Bank account is different from our records", f"Invoice: {reading.bank_account}, {reading.ifsc}. Our records: {seller['bank_account']}, {seller['ifsc']}.", where=["bank_account", "ifsc"])
        ours, theirs = seller["email"].split("@")[1], doc.sender.split("@")[-1]
        if ours != theirs:
            add("sender", "stop", "Sent from a different email address", f"It came from {doc.sender}. {seller['name']} normally writes from @{ours}.")
    if reading.buyer_gstin and reading.buyer_gstin != books.our_gstin:
        add("wrong_buyer", "ask", "Billed to the wrong GST number", f"It shows {reading.buyer_gstin}. Ours is {books.our_gstin}, so we could not claim the tax credit.", where=["buyer_gstin"])
    elif not reading.buyer_gstin and not missing:
        add("no_buyer", "ask", "Our GST number is missing", f"Ask for an invoice that shows {books.our_gstin}. Without it we may not get the tax credit.")

    # 4. Have we seen it before?
    for old in earlier:
        if old["supplier_gstin"] == reading.supplier_gstin and reading.invoice_number and old["invoice_number"] and same_number(old["invoice_number"]) == same_number(reading.invoice_number):
            changed = "" if old["invoice_number"] == reading.invoice_number else f" The number was {old['invoice_number']} then and is {reading.invoice_number} now."
            add("duplicate", "stop", "Looks like an invoice we already have", f"Same supplier and number as #{old['id']}.{changed}", where=["invoice_number"])
            break

    # 5. Does it match what we ordered and what arrived?
    order = books.orders.get(reading.po_number or "")
    if not reading.po_number and missing:
        pass  # not read yet, which is different from not printed
    elif not reading.po_number:
        add("no_order", "ask", "No order number", "Ask the supplier which order this is for.")
    elif not order or (seller and order["supplier_gstin"] != seller["gstin"]):
        add("no_order", "ask", "Order number does not match", f"{reading.po_number} is not an order we placed with this supplier.", where=["po_number"])
        order = None
    tax_due, billed = Decimal(0), defaultdict(Decimal)  # billed: units of each item so far on this invoice
    for i, line in enumerate(reading.lines):
        q, r, a = number(line.quantity), number(line.rate), number(line.amount)
        if None in (q, r, a):
            continue
        if abs(q * r - a) > ONE_RUPEE:
            add("arithmetic", "ask", "The sums are wrong", f"{line.description}: {q} × {rupees(r)} is {rupees(q * r)}, but the invoice says {rupees(a)}.", where=[f"line{i}.amount"])
        ordered = next((o for o in order["lines"] if o["hsn"] == line.hsn), None) if order else None
        if not order:
            continue
        if not ordered:
            add("not_ordered", "ask", "Item was not ordered", f"{line.description} is not on {reading.po_number}.", where=[f"line{i}.amount"])
            continue
        tax_due += a * ordered["gst_rate"] / 100
        if r > ordered["rate"]:
            add("price", "ask", "Price is above the order", f"{line.description}: {rupees(r)} billed, {rupees(ordered['rate'])} agreed. That is {rupees((r - ordered['rate']) * q)} extra before tax.", where=[f"line{i}.rate"])
        elif r < ordered["rate"]:
            add("cheaper", "note", "Price is below the order", f"{line.description}: {rupees(r)} billed, {rupees(ordered['rate'])} agreed.", where=[f"line{i}.rate"])
        before = sum((number(l["quantity"]) or 0 for old in earlier if old["po_number"] == reading.po_number and not old["stopped"] for l in old["lines"] if l["hsn"] == line.hsn), Decimal(0))
        billed[line.hsn] += q
        got = books.received[reading.po_number, line.hsn]
        if before + billed[line.hsn] > got:
            add("not_received", "ask", "Billed for more than arrived", f"{line.description}: {got} received, {before + billed[line.hsn]} billed" + (f" ({before} on an earlier invoice)." if before else "."), where=[f"line{i}.quantity"])

    # 6. Do the totals and the tax hold up?
    taxable, total = number(reading.taxable_value), number(reading.total)
    cgst, sgst, igst = (number(v) or Decimal(0) for v in (reading.cgst, reading.sgst, reading.igst))
    amounts = [number(l.amount) for l in reading.lines]
    if taxable is not None and amounts and None not in amounts and abs(sum(amounts) - taxable) > ONE_RUPEE:
        add("arithmetic", "ask", "The sums are wrong", f"The lines add up to {rupees(sum(amounts))}, but the invoice says {rupees(taxable)} before tax.", where=["taxable_value"])
    if None not in (taxable, total) and abs(taxable + cgst + sgst + igst - total) > ONE_RUPEE:
        add("arithmetic", "ask", "The sums are wrong", f"Value plus tax is {rupees(taxable + cgst + sgst + igst)}, but the invoice asks for {rupees(total)}.", where=["total"])
    if seller:
        same_state = gst.state(seller["gstin"]) == gst.state(books.our_gstin)
        if (same_state and igst) or (not same_state and (cgst or sgst)):
            add("tax_type", "ask", "Wrong kind of GST", "Supplier and buyer are in " + ("the same state, so it should be CGST + SGST, not IGST." if same_state else "different states, so it should be IGST, not CGST + SGST."), where=["cgst", "sgst", "igst"])
        if order and len(amounts) and not any(f.code == "not_ordered" for f in found) and abs(cgst + sgst + igst - tax_due) > ONE_RUPEE:
            add("tax_amount", "ask", "GST amount is not what the order rates give", f"Expected {rupees(tax_due)}, the invoice has {rupees(cgst + sgst + igst)}.", where=["cgst", "sgst", "igst"])
    my_check(reading, seller, add)
    return found


def pay_by(reading: Reading, received: str, seller: dict) -> tuple[date, str]:
    """Micro and small suppliers must be paid within 45 days if terms are agreed in writing, or 15 if not.
    Paying later means the buyer can deduct the cost only in the year it actually pays."""
    start, agreed = date.fromisoformat(received), int(seller["agreed_days"])
    if seller["size"] in ("micro", "small"):
        limit = min(agreed, 45) if agreed else 15
        why = f"{seller['size']} supplier, " + ("no written terms: 15 days" if not agreed else f"{agreed} days agreed, legal limit 45" if agreed > 45 else f"{agreed} days agreed")
        return start + timedelta(days=limit), why
    return start + timedelta(days=agreed or 30), f"{agreed or 30} days agreed" if agreed else "no written terms, 30 days assumed"
