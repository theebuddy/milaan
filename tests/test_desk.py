"""Decisions, corrections, the payment list and the log."""
import sqlite3

import pytest

from milaan.desk import NotAllowed
from milaan.evaluate import perfect
from milaan.model import Reading


def test_a_stop_needs_a_reason_and_an_outside_check(desk, of_kind):
    ident = of_kind("bank_changed")
    with pytest.raises(NotAllowed, match="why"):
        desk.decide(ident, "approved", "ok", True)
    with pytest.raises(NotAllowed, match="number we already had"):
        desk.decide(ident, "approved", "Spoke to the owner about it")
    assert desk.get(ident)["status"] == "waiting"
    assert desk.decide(ident, "approved", "Spoke to the owner on the old number", True)["status"] == "approved"


def test_an_unknown_supplier_or_an_unread_scan_can_never_be_approved(desk, of_kind, answers):
    for ident in (of_kind("unknown_supplier"), next(i for i, a in answers.items() if a["scan"])):
        with pytest.raises(NotAllowed, match="can't be approved"):
            desk.decide(ident, "approved", "Please just pay this one", True)


def test_an_approved_invoice_is_final(desk, of_kind):
    ident = of_kind("rounded")
    desk.decide(ident, "approved")
    with pytest.raises(NotAllowed):
        desk.decide(ident, "held")
    with pytest.raises(NotAllowed):
        desk.correct(ident, Reading.model_validate(desk.get(ident)["reading"]))


def test_typing_in_a_scan_runs_every_check_again(desk, answers):
    for ident in (i for i, a in answers.items() if a["scan"]):
        a = answers[ident]
        desk.correct(ident, perfect(a))
        item = desk.get(ident)
        assert item["read_by"] == "you" and any(f["level"] in ("ask", "stop") for f in item["findings"]) is a["problem"]


def test_a_typed_value_that_is_not_on_the_page_is_noticed(desk, of_kind):
    ident = of_kind("rounded")
    wrong = {**desk.get(ident)["reading"], "total": "1.00"}
    desk.correct(ident, Reading.model_validate(wrong))
    assert {"not_on_page", "arithmetic"} <= {f["code"] for f in desk.get(ident)["findings"]}


def test_sending_back_the_first_copy_clears_the_second(desk, of_kind):
    second = of_kind("resent")
    first = next(f for f in desk.get(second)["findings"] if f["code"] == "duplicate")["detail"].split("#")[1][:3]
    desk.decide(first, "returned", "Wrong address on it")
    assert desk.get(second)["findings"] == [] and desk.get(second)["advice"]["next_step"] == "approve"
    assert f"after #{first} changed" in desk.history(second)[0]["what"]
    desk.decide(first, "waiting")
    assert desk.get(second)["advice"]["next_step"] == "hold"


def test_payment_uses_our_bank_details_never_the_invoice(desk, of_kind):
    ident = of_kind("bank_changed")
    on_invoice = desk.get(ident)["reading"]["bank_account"]
    desk.decide(ident, "approved", "Supplier confirmed the old account", True)
    row = desk.to_pay()[0]
    assert row["account"] != on_invoice and row["account"] == desk.seller(desk.get(ident))["bank_account"]


def test_excel_treats_a_formula_in_an_invoice_as_text(desk, of_kind):
    ident = of_kind("rounded")
    trick = {**desk.get(ident)["reading"], "invoice_number": '=HYPERLINK("http://bad.example","Pay")'}
    desk.correct(ident, Reading.model_validate(trick))
    desk.decide(ident, "approved", "Testing a trick number")
    cell = desk.register().active["C2"]
    assert cell.data_type == "s" and cell.value.startswith("=HYPERLINK")


def test_the_log_only_grows(desk):
    before = len(desk.history())
    for change in ("DELETE FROM log", "UPDATE log SET what = 'nothing happened'"):
        with pytest.raises(sqlite3.IntegrityError):
            desk.db.execute(change)
    desk.db.rollback()
    desk.decide("001", "held", "Waiting for stores")
    assert len(desk.history()) > before and any(r["what"] == "Put on hold: Waiting for stores" for r in desk.history("001"))


def test_one_broken_email_does_not_block_the_rest(tmp_path, filled):
    import shutil
    from milaan.desk import Desk
    (tmp_path / "inbox").mkdir()
    shutil.copytree(filled.folder / "books", tmp_path / "books")
    (tmp_path / "inbox/001.eml").write_bytes(b"From: a@b.example\nDate: Thu, 01 Oct 2026 10:00:00 +0000\n\nno attachment")
    shutil.copy(filled.folder / "inbox/004.eml", tmp_path / "inbox/002.eml")
    small = Desk(tmp_path, ":memory:")
    small.fill()
    assert [i["id"] for i in small.all()] == ["002"] and small.broken == 1 and "Open it by hand" in small.history("001")[0]["what"]


def test_starting_again_clears_everything(desk):
    desk.decide("001", "held")
    desk.restart()
    assert desk.all() == [] and desk.history() == []
