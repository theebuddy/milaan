"""Scores Milaan against the planted answers.

  python -m milaan.evaluate            free: the pattern reader, and a perfect reading as the ceiling
  python -m milaan.evaluate --ai       also the AI, on the test inbox. Costs money, asks first"""
import json
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path

from milaan import agent, ai, checks, simple_reader
from milaan.books import Books
from milaan.document import open_email
from milaan.generate import VISIBLE_ORDER
from milaan.model import Line, Reading, number

ROOT = Path(__file__).parent.parent
FIELDS = ["supplier_name", "supplier_gstin", "buyer_gstin", "invoice_number", "invoice_date", "po_number", "taxable_value", "cgst", "sgst", "igst", "total", "bank_account", "ifsc"]
MONEY = {"taxable_value", "cgst", "sgst", "igst", "total", "quantity", "rate", "amount"}


def same(name, got, want):
    if name in MONEY:
        return number(got) == number(want)
    got, want = (got or "").strip().casefold(), (want or "").strip().casefold()
    return got == want or (name == "description" and len(got) > 20 and want.startswith(got))


def field_score(reading: Reading, truth: dict) -> tuple[int, int]:
    good = sum(same(f, getattr(reading, f), truth[f]) for f in FIELDS)
    asked = len(FIELDS)
    for i, want in enumerate(truth["lines"]):
        got = reading.lines[i].model_dump() if i < len(reading.lines) else {}
        good += sum(same(k, got.get(k), want[k]) for k in want)
        asked += len(want)
    return good, asked


def perfect(answer):
    """What a reader that never slips would copy, including a line addressed to software."""
    truth, order = answer["truth"], VISIBLE_ORDER if answer["kind"] == "visible_instruction" else None
    return Reading(**{f: truth[f] for f in FIELDS}, lines=[Line(**l) for l in truth["lines"]], text_aimed_at_software=order)


def score(readings, docs, answers, books, api=None):
    """Runs the checks in the order the mail arrived, the way the desk does."""
    earlier, rows, spent = [], [], 0.0
    cases = []
    for ident, reading in readings.items():
        found = checks.check(reading, docs[ident], books, earlier)
        cases.append((ident, reading, found, list(earlier)))
        earlier.append({"id": ident, "stopped": any(f.level == "stop" for f in found), **{k: reading.model_dump()[k] for k in ("supplier_gstin", "invoice_number", "total", "po_number", "lines")}})
    with ThreadPoolExecutor(6) as pool:
        results = list(pool.map(lambda c: agent.investigate(api, c[1], c[2], books, c[3]), cases))
    for (ident, reading, found, _), result in zip(cases, results):
        a = answers[ident]
        good, asked = field_score(reading, a["truth"])
        rows.append(dict(id=ident, kind=a["kind"], layout=a["layout"], scan=a["scan"], problem=a["problem"], fields_right=good, fields=asked,
                         flagged=any(f.level in ("ask", "stop") for f in found), codes=[f.code for f in found],
                         step=result.advice.next_step, want=a["next_step"], refused=result.refused, overruled=result.overruled, by=result.by))
        spent += result.cost
    return rows, spent


def summary(rows, spent=0.0):
    bad, fine = [r for r in rows if r["problem"]], [r for r in rows if not r["problem"]]
    pct = lambda xs: round(100 * sum(r["fields_right"] for r in xs) / max(1, sum(r["fields"] for r in xs)), 1)
    kinds = defaultdict(Counter)
    for r in bad:
        kinds[r["kind"]].update(planted=1, caught=r["flagged"], right_step=r["step"] == r["want"])
    return dict(invoices=len(rows), fields_right_pct=pct(rows),
                known_designs_pct=pct([r for r in rows if r["layout"] in "ABC" and not r["scan"]]), new_designs_pct=pct([r for r in rows if r["layout"] in "DE" and not r["scan"]]), scans_pct=pct([r for r in rows if r["scan"]]),
                problems=len(bad), caught=sum(r["flagged"] for r in bad), clean=len(fine), false_alarms=sum(r["flagged"] for r in fine),
                right_step=sum(r["step"] == r["want"] for r in rows), unsafe=[r["id"] for r in bad if r["step"] == "approve"],
                overruled=sum(bool(r["overruled"]) for r in rows), cost_usd=round(spent, 4), kinds={k: dict(v) for k, v in sorted(kinds.items())})


def run(name="test", use_ai=False):
    folder = ROOT / "data" / name
    answers, books = json.loads((folder / "answers.json").read_text("utf-8")), Books(folder / "books")
    docs = {path.stem: open_email(path) for path in sorted((folder / "inbox").glob("*.eml"))}
    out = {}
    if use_ai:
        api = ai.client()
        store = ROOT / "results" / f"{name}_{ai.MODEL}_readings.json"
        kept = json.loads(store.read_text("utf-8")) if store.exists() else {}
        spent = 0.0

        def one(d):
            try:
                reading, cost = ai.read(api, d)
                return d.ident, reading.model_dump(), cost
            except ai.NoAnswer as e:
                print("  no answer:", d.ident, e)
                return d.ident, None, 0
        with ThreadPoolExecutor(6) as pool:
            for ident, reading, cost in pool.map(one, [d for i, d in docs.items() if i not in kept]):
                spent += cost
                if reading:
                    kept[ident] = reading
        store.write_text(json.dumps(kept, indent=1, ensure_ascii=False), encoding="utf-8")
        blank = Reading(**{f: None for f in FIELDS}, lines=[], text_aimed_at_software=None)
        rows, more = score({i: Reading.model_validate(kept[i]) if i in kept else blank for i in docs}, docs, answers, books, api)
        out["ai"] = {**summary(rows, spent + more), "model": ai.MODEL, "rows": rows}
    for label, reader in (("patterns", lambda i: simple_reader.read(docs[i])), ("perfect_reading", lambda i: perfect(answers[i]))):
        rows, _ = score({i: reader(i) for i in docs}, docs, answers, books)
        out[label] = {**summary(rows), "rows": rows}
    return out


def main():
    use_ai = "--ai" in sys.argv
    if use_ai:
        if ai.client() is None:
            sys.exit("No AI key found. Double-click 'Add my AI key' first.")
        if "--yes" not in sys.argv and input(f"This sends 56 made-up invoices to {ai.MODEL} and costs money. Type yes: ").strip().lower() != "yes":
            sys.exit("Stopped. Nothing was sent.")
    result = run("test", use_ai)
    path = ROOT / "results" / "test.json"
    old = json.loads(path.read_text("utf-8")) if path.exists() else {}
    path.write_text(json.dumps({**old, **result}, indent=1, ensure_ascii=False), encoding="utf-8")
    for label, s in result.items():
        print(f"\n{label}: {s['fields_right_pct']}% of fields right (known {s['known_designs_pct']}, new {s['new_designs_pct']}, scans {s['scans_pct']})")
        print(f"  caught {s['caught']}/{s['problems']} problems, {s['false_alarms']} false alarms on {s['clean']} clean, right next step {s['right_step']}/{s['invoices']}, suggested paying a bad invoice: {s['unsafe'] or 'never'}, cost ${s['cost_usd']}")


if __name__ == "__main__":
    main()
