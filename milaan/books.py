"""The company's own records: suppliers, orders, deliveries and notes. Read-only."""
import csv
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

OUR_NAME = "Suvarna Home Appliances Pvt Ltd"


class Books:
    def __init__(self, folder: Path):
        def rows(name):
            with open(folder / f"{name}.csv", encoding="utf-8", newline="") as f:
                return list(csv.DictReader(f))

        self.our_gstin = rows("company")[0]["gstin"]
        self.suppliers = {r["gstin"]: r for r in rows("suppliers")}
        self.orders = {r["po_number"]: {**r, "lines": []} for r in rows("orders")}
        for r in rows("order_lines"):
            r["quantity"], r["rate"], r["gst_rate"] = Decimal(r["quantity"]), Decimal(r["rate"]), Decimal(r["gst_rate"])
            self.orders[r["po_number"]]["lines"].append(r)
        self.received = defaultdict(Decimal)
        self.receipts = rows("receipts")
        for r in self.receipts:
            self.received[r["po_number"], r["hsn"]] += Decimal(r["quantity"])
        self.notes = rows("notes")
