"""The desk where a person decides. Keeps every invoice, every decision and a log in one SQLite file."""
import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font

from milaan import agent, ai, checks, simple_reader
from milaan.books import Books
from milaan.document import Document, open_email
from milaan.model import Reading, number

TABLES = """
CREATE TABLE IF NOT EXISTS invoices (
  id TEXT PRIMARY KEY, received TEXT, sender TEXT, subject TEXT, reading TEXT, read_by TEXT, findings TEXT,
  advice TEXT, status TEXT NOT NULL DEFAULT 'waiting' CHECK (status IN ('waiting','approved','held','returned')),
  reason TEXT, decided_at TEXT, cost REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS log (n INTEGER PRIMARY KEY, at TEXT, invoice TEXT, who TEXT, what TEXT);
CREATE TRIGGER IF NOT EXISTS log_fixed BEFORE UPDATE ON log BEGIN SELECT RAISE(ABORT, 'the log cannot be changed'); END;
CREATE TRIGGER IF NOT EXISTS log_kept BEFORE DELETE ON log BEGIN SELECT RAISE(ABORT, 'the log cannot be deleted'); END;
"""


class NotAllowed(Exception):
    pass


class Desk:
    def __init__(self, folder: Path, database: str | Path):
        self.folder, self.books, self.documents, self.broken = Path(folder), Books(Path(folder) / "books"), {}, 0
        self.lock = threading.RLock()
        self.db = sqlite3.connect(database, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(TABLES)

    def write(self, invoice, who, what):
        self.db.execute("INSERT INTO log (at, invoice, who, what) VALUES (?,?,?,?)", (datetime.now().isoformat(timespec="seconds"), invoice, who, what))

    def earlier(self, before: str) -> list[dict]:
        out = []
        for r in self.db.execute("SELECT * FROM invoices WHERE id < ? AND status != 'returned' ORDER BY id", (before,)):
            reading = json.loads(r["reading"])
            stopped = any(f["level"] == "stop" for f in json.loads(r["findings"])) and r["status"] != "approved"
            out.append({"id": r["id"], "stopped": stopped, **{k: reading[k] for k in ("supplier_gstin", "invoice_number", "total", "po_number", "lines")}})
        return out

    def document(self, ident) -> Document:
        """Opening a PDF takes about a third of a second, so each one is kept after the first time."""
        if ident not in self.documents:
            self.documents[ident] = open_email(self.folder / "inbox" / f"{ident}.eml")
        return self.documents[ident]

    def take_in(self, ident: str, api=None):
        """Read, check, look into, and put on the desk. The AI is used only when `api` is given."""
        doc, spent = self.document(ident), 0.0
        if api:
            try:
                (reading, spent), by = ai.read(api, doc), "AI"
            except Exception as problem:  # a failed reading must never lose an invoice
                reading, by, api = simple_reader.read(doc), f"the simple reader, because the AI failed ({type(problem).__name__})", None
        else:
            reading, by = simple_reader.read(doc), "the simple reader"
        return self.put(doc, reading, by, spent, api)

    def put(self, doc: Document, reading: Reading, by: str, spent=0.0, api=None):
        earlier = self.earlier(doc.ident)
        findings = checks.check(reading, doc, self.books, earlier)
        result = agent.investigate(api, reading, findings, self.books, earlier)
        with self.lock, self.db:
            old = self.db.execute("SELECT status, cost FROM invoices WHERE id = ?", (doc.ident,)).fetchone()
            if old and old["status"] == "approved":
                raise NotAllowed("This invoice is already approved, so its details can't change.")
            self.db.execute("INSERT OR REPLACE INTO invoices (id, received, sender, subject, reading, read_by, findings, advice, cost) VALUES (?,?,?,?,?,?,?,?,?)",
                            (doc.ident, doc.received, doc.sender, doc.subject, reading.model_dump_json(), by, *self.packed(findings, result), spent + result.cost + (old["cost"] if old else 0)))
            self.write(doc.ident, "You" if by == "you" else "Milaan", f"Read by {by}. {self.summary(findings, result)}")
            for name in result.refused:
                self.write(doc.ident, "Milaan", f"Refused: the AI asked for '{name}', which it is not allowed to do.")
            self.recheck(doc.ident)
        return result

    @staticmethod
    def packed(findings, result):
        advice = {**result.advice.model_dump(), "by": result.by, "looked_at": result.looked_at, "refused": result.refused, "overruled": result.overruled}
        return json.dumps([f.dict() for f in findings]), json.dumps(advice)

    @staticmethod
    def summary(findings, result):
        count = {0: "Nothing to report", 1: "1 finding"}.get(len(findings), f"{len(findings)} findings")
        return f"{count}. Suggested: {result.advice.next_step.replace('_', ' ')}."

    def recheck(self, after: str):
        """A later invoice may look like a copy only because of this one, so check the waiting ones again."""
        for (ident,) in self.db.execute("SELECT id FROM invoices WHERE id > ? AND status = 'waiting' ORDER BY id", (after,)).fetchall():
            item, earlier = self.get(ident), self.earlier(ident)
            reading = Reading.model_validate(item["reading"])
            findings = checks.check(reading, self.document(ident), self.books, earlier)
            if json.dumps([f.dict() for f in findings]) != json.dumps(item["findings"]):
                result = agent.investigate(None, reading, findings, self.books, earlier)
                self.db.execute("UPDATE invoices SET findings = ?, advice = ? WHERE id = ?", (*self.packed(findings, result), ident))
                self.write(ident, "Milaan", f"Checked again after #{after} changed. {self.summary(findings, result)}")

    def correct(self, ident, reading: Reading):
        """A person types in or fixes what was read. Every check then runs again on the new values."""
        self.get(ident)
        return self.put(self.document(ident), reading, "you")

    def ask_ai(self, ident, api):
        self.get(ident)
        return self.take_in(ident, api)

    def inbox(self) -> list[str]:
        return [p.stem for p in sorted((self.folder / "inbox").glob("*.eml"))]

    def fill(self):
        self.broken = 0
        known = {r[0] for r in self.db.execute("SELECT id FROM invoices").fetchall()}
        for ident in self.inbox():
            if ident not in known:
                try:
                    self.take_in(ident)
                except Exception as problem:  # one broken email must not block the rest
                    self.broken += 1
                    with self.lock, self.db:
                        self.write(ident, "Milaan", f"Could not open this email ({type(problem).__name__}). Open it by hand.")

    def restart(self):
        """Throws away every decision and starts the practice inbox again."""
        with self.lock:
            self.db.executescript("DROP TABLE IF EXISTS invoices; DROP TABLE IF EXISTS log;" + TABLES)

    def get(self, ident) -> dict:
        with self.lock:
            row = self.db.execute("SELECT * FROM invoices WHERE id = ?", (ident,)).fetchone()
        if not row:
            raise KeyError(ident)
        return {**dict(row), **{k: json.loads(row[k]) for k in ("reading", "findings", "advice")}}

    def all(self):
        with self.lock:
            return [self.get(r[0]) for r in self.db.execute("SELECT id FROM invoices ORDER BY id").fetchall()]

    def decide(self, ident, decision, reason="", checked_outside=False):
        """The only place an invoice can become 'approved'. Nothing in agent.py can reach it."""
        with self.lock, self.db:
            item = self.get(ident)
            if decision not in ("approved", "held", "returned", "waiting"):
                raise NotAllowed("Unknown decision.")
            if item["status"] == "approved":
                raise NotAllowed("This invoice is already approved.")
            levels, reason = {f["level"] for f in item["findings"]}, reason.strip()
            if decision == "approved":
                if any(f["code"] in ("unread", "unknown_supplier") for f in item["findings"]):
                    raise NotAllowed("This can't be approved until the supplier and every figure are known.")
                if levels & {"ask", "stop"} and len(reason) < 10:
                    raise NotAllowed("Write why this is fine to pay. A few words are enough.")
                if "stop" in levels and not checked_outside:
                    raise NotAllowed("Confirm that you checked this with the supplier on a number we already had.")
            self.db.execute("UPDATE invoices SET status = ?, reason = ?, decided_at = ? WHERE id = ?", (decision, reason, datetime.now().isoformat(timespec="seconds"), ident))
            words = {"approved": "Approved for payment", "held": "Put on hold", "returned": "Marked as sent back", "waiting": "Moved back to waiting"}[decision]
            self.write(ident, "You", words + (f": {reason}" if reason else ""))
            self.recheck(ident)
        return self.get(ident)

    def seller(self, item):
        r = item["reading"]
        return self.books.suppliers.get(r["supplier_gstin"] or "") or next((s for s in self.books.suppliers.values() if s["name"].casefold() == (r["supplier_name"] or "").casefold()), None)

    def to_pay(self) -> list[dict]:
        """Approved invoices, earliest due date first. The bank account comes from our books, never from the invoice."""
        rows = []
        for item in self.all():
            if item["status"] == "approved" and (seller := self.seller(item)):
                reading = Reading.model_validate(item["reading"])
                day, why = checks.pay_by(reading, item["received"], seller)
                rows.append(dict(id=item["id"], pay_by=day, supplier=seller["name"], invoice=reading.invoice_number, order=reading.po_number, amount=number(reading.total),
                                 account=seller["bank_account"], ifsc=seller["ifsc"], why=why, note=item["reason"] or ""))
        return sorted(rows, key=lambda r: (r["pay_by"], r["id"]))

    def register(self) -> Workbook:
        book = Workbook()
        sheet = book.active
        sheet.title = "To pay"
        sheet.append(["Pay by", "Supplier", "Invoice", "Order", "Amount (Rs)", "Account on our records", "IFSC", "Why this date", "Approval note"])
        for row in self.to_pay():
            sheet.append([v for k, v in row.items() if k != "id"])
            for cell in sheet[sheet.max_row]:  # a supplier could name an invoice '=HYPERLINK(...)'. Excel must treat it as text
                if isinstance(cell.value, str):
                    cell.data_type = "s"
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        for column, width in zip("ABCDEFGHI", (12, 28, 18, 12, 16, 24, 14, 40, 44)):
            sheet.column_dimensions[column].width = width
        for row in sheet.iter_rows(min_row=2):
            row[0].number_format, row[4].number_format = "dd mmm yyyy", "#,##,##0.00"
        sheet.freeze_panes = "A2"
        return book

    def history(self, ident=None) -> list[dict]:
        where, args = ("WHERE invoice = ?", (ident,)) if ident else ("", ())
        with self.lock:
            return [dict(r) for r in self.db.execute(f"SELECT n, at, invoice, who, what FROM log {where} ORDER BY n DESC", args).fetchall()]
