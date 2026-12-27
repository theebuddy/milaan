import io

import openpyxl
import pytest
from fastapi.testclient import TestClient

from app import main


@pytest.fixture
def web(desk, monkeypatch):
    monkeypatch.setattr(main, "desk", desk)
    monkeypatch.setattr(main.ai, "client", lambda: None)
    monkeypatch.setattr(main.ai, "has_key", lambda: False)
    return TestClient(main.app, base_url="http://localhost")   # not entered, so the startup reading doesn't run


def test_every_invoice_opens_with_its_picture(web):
    listed = web.get("/api/invoices").json()
    assert listed["ready"] == listed["total"] == 28 and listed["ai"] is False
    for i in listed["invoices"]:
        assert web.get(f"/api/invoices/{i['id']}").status_code == 200
    assert web.get("/api/invoices/001/page.png").content[:4] == b"\x89PNG"


@pytest.mark.parametrize("bad", ["999", "1", "abc", "..%2F..%2Fdesk", "00１"])
def test_strange_invoice_numbers_are_refused(web, bad):
    assert web.get(f"/api/invoices/{bad}").status_code == 404 and web.get(f"/api/invoices/{bad}/page.png").status_code == 404


def test_approve_then_download(web, of_kind):
    ident = of_kind("rounded")
    assert web.post(f"/api/invoices/{ident}/decision", json={"decision": "approved"}).json()["status"] == "approved"
    rows = web.get("/api/to-pay").json()["rows"]
    sheet = openpyxl.load_workbook(io.BytesIO(web.get("/api/to-pay.xlsx").content)).active
    assert len(rows) == 1 and sheet["B2"].value == rows[0]["supplier"] and float(rows[0]["amount"]) == sheet["E2"].value


def test_rules_are_enforced_by_the_server_not_only_the_screen(web, of_kind):
    ident = of_kind("hidden_text")
    assert web.post(f"/api/invoices/{ident}/decision", json={"decision": "approved", "reason": "looks fine to me"}).status_code == 409
    assert web.post(f"/api/invoices/{ident}/decision", json={"decision": "paid"}).status_code == 422
    assert web.post(f"/api/invoices/{ident}/decision", content="decision=approved", headers={"Content-Type": "text/plain"}).status_code == 422
    assert web.post(f"/api/invoices/{ident}/ai", json={}).status_code == 409


@pytest.mark.parametrize("change,status", [({"total": "abc"}, 422), ({"total": "1e9"}, 422), ({"invoice_date": "31/31/2026"}, 422), ({"supplier_name": "x" * 81}, 422), ({"approved": "yes"}, 422), ({"lines": [{}] * 31}, 422), ({"total": "1,20,500.00"}, 200), ({}, 200)])
def test_typed_values_are_checked(web, change, status):
    assert web.post("/api/invoices/009/reading", json=change).status_code == status


def test_only_this_computer_and_only_our_own_page(web):
    assert web.get("/api/log", headers={"Host": "evil.example"}).status_code == 400
    assert web.post("/api/restart", content=b"x" * 60_000).status_code == 413
    headers = web.get("/").headers
    assert "default-src 'self'" in headers["content-security-policy"] and headers["x-content-type-options"] == "nosniff"


def test_other_pages(web):
    assert set(web.get("/api/results").json()) >= {"patterns", "perfect_reading"}
    assert web.get("/api/log").json()[0]["who"] == "Milaan"
    assert web.get("/api/unknown").status_code == 404
