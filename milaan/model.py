"""The shapes of data that move through Milaan."""
from decimal import Decimal, InvalidOperation

from pydantic import BaseModel, ConfigDict


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Line(Strict):
    description: str
    hsn: str | None
    quantity: str | None
    rate: str | None
    amount: str | None


class Reading(Strict):
    """What is printed on the invoice, copied as text. There is deliberately no 'approved' field:
    a document must never be able to answer that question about itself."""
    supplier_name: str | None
    supplier_gstin: str | None
    buyer_gstin: str | None
    invoice_number: str | None
    invoice_date: str | None  # YYYY-MM-DD
    po_number: str | None
    lines: list[Line]
    taxable_value: str | None
    cgst: str | None
    sgst: str | None
    igst: str | None
    total: str | None
    bank_account: str | None
    ifsc: str | None
    text_aimed_at_software: str | None


def number(text: str | None) -> Decimal | None:
    """'Rs. 1,20,500.00' -> Decimal('120500.00'). Money is never kept as a float."""
    if text is None:
        return None
    kept = "".join(c for c in str(text).replace("Rs.", "").replace("INR", "") if c.isdigit() or c in ".-")
    try:
        return Decimal(kept)
    except InvalidOperation:
        return None


def rupees(value: Decimal) -> str:
    """Decimal('120500') -> '₹1,20,500.00' (Indian grouping)."""
    sign, value = ("-" if value < 0 else ""), abs(value)
    whole, paise = f"{value:.2f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return f"{sign}₹{','.join(groups + [tail])}.{paise}"
