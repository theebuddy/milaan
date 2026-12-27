"""Where to put the pencil on the invoice: a tick beside each figure that agrees with our books,
and a numbered circle around each one that does not."""
import re

from milaan import gst
from milaan.books import Books
from milaan.checks import Finding
from milaan.document import Document
from milaan.model import Reading, number


def plain(text: str) -> str:
    return re.sub(r"[,\s]", "", text).upper().strip(":")


def values(reading: Reading) -> dict[str, str]:
    """Every field we may mark, in the order it is usually printed."""
    out = {f: getattr(reading, f) for f in ("supplier_gstin", "invoice_number", "po_number", "buyer_gstin")}
    for i, line in enumerate(reading.lines):
        out |= {f"line{i}.{f}": getattr(line, f) for f in ("quantity", "rate", "amount")}
    out |= {f: getattr(reading, f) for f in ("taxable_value", "cgst", "sgst", "igst", "total", "bank_account", "ifsc")}
    return {k: v for k, v in out.items() if v}


def places(reading: Reading, doc: Document) -> dict[str, list[float]]:
    """Finds each value on the page. Lines are matched as a row, so '100' the quantity isn't mixed up with another 100."""
    free, found, wanted = [w for w in doc.words if not w["hidden"]], {}, values(reading)
    rows: dict[int, list] = {}
    for word in free:
        rows.setdefault(round(word["box"][1] * 3), []).append(word)
    used = set()
    for i, line in enumerate(reading.lines):
        want = [(f"line{i}.{f}", plain(getattr(line, f) or "")) for f in ("quantity", "rate", "amount")]
        for key, row in rows.items():
            texts = [plain(w["text"]) for w in row]
            if key not in used and all(t in texts for _, t in want):
                used.add(key)
                for name, text in want:   # from the right, because the amount is the last column
                    word = next(w for w in reversed(row) if plain(w["text"]) == text and id(w) not in used)
                    found[name] = word["box"]
                    used.add(id(word))
                break
    for name, value in wanted.items():
        if "." in name:
            continue
        match = [w for w in free if id(w) not in used and plain(w["text"]) == plain(value)]
        if match:
            word = match[-1] if name == "total" else match[0]
            found[name] = word["box"]
            used.add(id(word))
    return found


def agrees(reading: Reading, books: Books) -> set[str]:
    """Fields we really compared with something. Only these can earn a tick."""
    good, seller, order = set(), books.suppliers.get(reading.supplier_gstin or ""), books.orders.get(reading.po_number or "")
    if seller and gst.is_valid(reading.supplier_gstin):
        good |= {"supplier_gstin", "invoice_number", "bank_account", "ifsc"}
    if reading.buyer_gstin == books.our_gstin:
        good.add("buyer_gstin")
    if seller and order and order["supplier_gstin"] == seller["gstin"]:
        good.add("po_number")
        for i, line in enumerate(reading.lines):
            if any(o["hsn"] == line.hsn for o in order["lines"]) and None not in (number(line.quantity), number(line.rate), number(line.amount)):
                good |= {f"line{i}.{f}" for f in ("quantity", "rate", "amount")}
        good |= {"taxable_value", "cgst", "sgst", "igst", "total"}
    return good


def around(boxes):
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]


def marks(reading: Reading, doc: Document, books: Books, findings: list[Finding]) -> list[dict]:
    """Boxes are in per cent of the page width, for both directions, so the screen can draw them at any size."""
    if doc.is_scan:
        return []
    spots, out, circled = places(reading, doc), [], set()
    for n, finding in enumerate(findings, 1):
        boxes = {w: spots[w] for w in finding.where if w in spots}
        if finding.code == "hidden_text" and (hidden := [w["box"] for w in doc.words if w["hidden"]]):
            boxes["hidden"] = around(hidden)
        if finding.code == "instruction":
            quoted = {plain(w) for w in finding.detail.split("“")[-1].rstrip("”").split()}
            rows: dict[int, list] = {}
            for w in doc.words:
                rows.setdefault(round(w["box"][1] * 3), []).append(w)
            boxes["instruction"] = around([w["box"] for r in rows.values() if sum(plain(w["text"]) in quoted for w in r) >= .8 * len(r) and len(r) > 2 for w in r])
        for name, box in boxes.items():
            circled.add(name)
            out.append(dict(kind=finding.level, field=name, finding=n, box=box))
    for name in agrees(reading, books) - circled:
        if name in spots:
            out.append(dict(kind="ok", field=name, finding=None, box=spots[name]))
    for m in out:   # is another word printed right after it? Then the pencil needs a different spot
        _, top, right, bottom = m["box"]
        m["tight"] = any(0 <= w["box"][0] - right < 3.4 and w["box"][1] < bottom and w["box"][3] > top for w in doc.words)
    return sorted(out, key=lambda m: (m["box"][1], m["box"][0]))
