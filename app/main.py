"""Milaan's screen and the few actions behind it. Runs on your own computer, on made-up invoices."""
import io
import json
import os
import re
import threading
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel, Field, StringConstraints

from milaan import ai
from milaan.checks import Finding, pay_by
from milaan.desk import Desk, NotAllowed
from milaan.marks import marks
from milaan.model import Line, Reading, Strict, number

ROOT = Path(__file__).resolve().parent.parent
FOLDER, DATABASE = ROOT / "data" / "practice", os.environ.get("MILAAN_DB", ROOT / "data" / "desk.db")
desk = Desk(FOLDER, DATABASE)


@asynccontextmanager
async def start(app):
    # Reading 28 PDFs takes a few seconds, so the page opens at once and the invoices arrive as they are read.
    threading.Thread(target=desk.fill, daemon=True).start()
    yield


app = FastAPI(title="Milaan", description="Checks supplier invoices on made-up data.", docs_url=None, redoc_url=None, max_body_size=50_000, lifespan=start)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=os.environ.get("MILAAN_HOSTS", "localhost,127.0.0.1").split(","))
api = APIRouter(prefix="/api")


@app.middleware("http")
async def safety_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith("/api"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


def known(ident: str) -> str:
    if not re.fullmatch(r"\d{3}", ident) or ident not in {i["id"] for i in desk.all()}:
        raise HTTPException(404, "There is no invoice with this number.")
    return ident


Known = Annotated[str, Depends(known)]
Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)]


class Decision(BaseModel):
    decision: Literal["approved", "held", "returned", "waiting"]
    reason: Annotated[str, Field(max_length=500)] = ""
    checked_outside: bool = False


class TypedLine(Strict):
    description: Short = ""
    hsn: Short = ""
    quantity: Short = ""
    rate: Short = ""
    amount: Short = ""


class Typed(Strict):
    """What a person types in for a scanned page. Blank means it is not printed on the invoice."""
    supplier_name: Short = ""
    supplier_gstin: Short = ""
    buyer_gstin: Short = ""
    invoice_number: Short = ""
    invoice_date: date | None = None
    po_number: Short = ""
    taxable_value: Short = ""
    cgst: Short = ""
    sgst: Short = ""
    igst: Short = ""
    total: Short = ""
    bank_account: Short = ""
    ifsc: Short = ""
    lines: Annotated[list[TypedLine], Field(max_length=30)] = []

    def reading(self) -> Reading:
        values = {k: v or None for k, v in self.model_dump(exclude={"lines", "invoice_date"}).items()}
        lines = [Line(**{**{k: v or None for k, v in l.model_dump().items()}, "description": l.description or "Item"}) for l in self.lines if any(l.model_dump().values())]
        for label, value in [(k.replace("_", " "), values[k]) for k in ("taxable_value", "cgst", "sgst", "igst", "total")] + [(k, getattr(l, k)) for l in lines for k in ("quantity", "rate", "amount")]:
            if value and not re.fullmatch(r"[\d,]+(\.\d+)?", value):
                raise HTTPException(422, f"“{value}” is not a number. Use digits only for {label}, like 1,20,500.00.")
        return Reading(**values, invoice_date=self.invoice_date.isoformat() if self.invoice_date else None, lines=lines, text_aimed_at_software=None)


def row(item: dict) -> dict:
    r, findings = item["reading"], item["findings"]
    main = next((f for level in ("stop", "ask", "note") for f in findings if f["level"] == level), None)
    return {"id": item["id"], "received": item["received"], "supplier": r["supplier_name"] or item["subject"], "number": r["invoice_number"], "total": r["total"],
            "status": item["status"], "step": item["advice"]["next_step"], "main": main["title"] if main else "Everything matches"}


def full(ident: str) -> dict:
    item = desk.get(ident)
    reading, doc, seller = Reading.model_validate(item["reading"]), desk.document(ident), desk.seller(item)
    due = pay_by(reading, item["received"], seller) if seller else None
    order = desk.books.orders.get(reading.po_number or "")
    return {**row(item), "sender": item["sender"], "subject": item["subject"], "scan": doc.is_scan, "read_by": item["read_by"], "cost": item["cost"],
            "reading": item["reading"], "findings": item["findings"], "advice": item["advice"], "reason": item["reason"], "decided_at": item["decided_at"],
            "marks": marks(reading, doc, desk.books, [Finding(**f) for f in item["findings"]]),
            "seller": {k: seller[k] for k in ("name", "phone", "size", "bank_account", "ifsc")} if seller else None,
            "order": [{"description": l["description"], "quantity": str(l["quantity"]), "rate": str(l["rate"]), "received": str(desk.books.received[order["po_number"], l["hsn"]])} for l in order["lines"]] if order else [],
            "notes": [n for n in desk.books.notes if reading.po_number and n["po_number"] == reading.po_number],
            "due": {"day": due[0], "why": due[1]} if due else None, "history": desk.history(ident)}


@api.get("/invoices")
def invoices() -> dict:
    ready, total = desk.all(), len(desk.inbox())
    return {"total": total, "ready": len(ready), "broken": desk.broken, "ai": ai.has_key(), "invoices": [row(i) for i in ready]}


@api.get("/invoices/{ident}")
def invoice(ident: Known) -> dict:
    return full(ident)


@api.get("/invoices/{ident}/page.png", response_class=Response)
def page(ident: Known) -> Response:
    return Response(desk.document(ident).png, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


@api.post("/invoices/{ident}/decision")
def decide(ident: Known, body: Decision) -> dict:
    try:
        desk.decide(ident, body.decision, body.reason, body.checked_outside)
    except NotAllowed as no:
        raise HTTPException(409, str(no)) from None
    return full(ident)


@api.post("/invoices/{ident}/reading")
def correct(ident: Known, body: Typed) -> dict:
    try:
        desk.correct(ident, body.reading())
    except NotAllowed as no:
        raise HTTPException(409, str(no)) from None
    return full(ident)


@api.post("/invoices/{ident}/ai")
def use_ai(ident: Known) -> dict:
    """Spends money, so it runs only when a person presses the button, one invoice at a time."""
    if not (client := ai.client()):
        raise HTTPException(409, "Add your AI key first.")
    try:
        desk.ask_ai(ident, client)
    except NotAllowed as no:
        raise HTTPException(409, str(no)) from None
    return full(ident)


@api.get("/to-pay")
def to_pay() -> dict:
    rows = desk.to_pay()
    return {"rows": [{**r, "amount": str(r["amount"])} for r in rows], "total": str(sum((r["amount"] for r in rows), number("0")))}


@api.get("/to-pay.xlsx", response_class=Response)
def register() -> Response:
    out = io.BytesIO()
    desk.register().save(out)
    return Response(out.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="milaan-to-pay.xlsx"'})


@api.get("/log")
def log() -> list[dict]:
    return desk.history()


@api.get("/results")
def results() -> dict:
    found = json.loads((ROOT / "results/test.json").read_text("utf-8"))
    return {name: {k: v for k, v in s.items() if k != "rows"} for name, s in found.items()}


@api.post("/restart")
def restart() -> dict:
    """Practice only: clears every decision and puts all invoices back."""
    desk.restart()
    threading.Thread(target=desk.fill, daemon=True).start()
    return {"restarted": True}


@app.get("/health")
def health() -> dict:
    return {"ok": True}


app.include_router(api)
app.frontend("/", directory=str(ROOT / "web"))
