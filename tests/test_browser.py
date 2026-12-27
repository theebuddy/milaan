"""Drives the real app in Chrome: every page, every control, three screen sizes, and an accessibility check."""
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from playwright.sync_api import expect, sync_playwright

from app import main
from milaan.evaluate import perfect

SIZES = {"desktop": (1440, 900), "tablet": (820, 1100), "phone": (375, 780)}
AXE = (Path(__file__).parent / "vendor/axe.min.js").read_text("utf-8")


@pytest.fixture(scope="module")
def chrome():
    with socket.socket() as s:   # a free port, so parts can run side by side
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(main.app, port=port, log_level="error", lifespan="off"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome")
        yield b, f"http://127.0.0.1:{port}/"
        b.close()
    server.should_exit = True


@pytest.fixture
def page(chrome, desk, monkeypatch):
    monkeypatch.setattr(main, "desk", desk)
    monkeypatch.setattr(main.ai, "client", lambda: None)
    monkeypatch.setattr(main.ai, "has_key", lambda: False)
    browser, url = chrome
    ctx = browser.new_context(viewport={"width": 1440, "height": 900}, base_url=url, reduced_motion="reduce")
    ctx.set_default_timeout(6000)
    pg = ctx.new_page()
    pg.problems = []
    pg.on("console", lambda m: m.type in ("error", "warning") and pg.problems.append(m.text))
    pg.on("pageerror", lambda e: pg.problems.append(str(e)))
    yield pg
    ctx.close()


def go(page, path):
    page.goto("#/" + path)
    page.wait_for_selector("main h1:visible, .queue a:visible")
    page.wait_for_load_state("networkidle")


def test_opening_the_app_shows_the_most_urgent_invoice(page):
    go(page, "")
    expect(page.locator(".verdict h2")).to_have_text("Don't pay yet")
    expect(page.locator(".queue a")).to_have_count(28)
    assert page.problems == []


def test_a_changed_bank_account_from_warning_to_payment_list(page, of_kind):
    go(page, "invoice/" + of_kind("bank_changed"))
    expect(page.locator(".mark.stop")).to_have_count(2)
    page.get_by_role("button", name="Approve for payment").click()
    expect(page.locator(".decide .error")).to_contain_text("Write why")
    page.get_by_label("Note (needed if you approve)").fill("The owner confirmed the old account")
    page.get_by_role("button", name="Approve for payment").click()
    expect(page.locator(".decide .error")).to_contain_text("number we already had")
    page.get_by_label("I checked this with the supplier").check()
    page.get_by_role("button", name="Approve for payment").click()
    expect(page.locator(".verdict h2")).to_have_text("Approved for payment")
    page.get_by_role("link", name="See it in the payment list").click()
    expect(page.locator("tr")).to_have_count(2)
    with page.expect_download() as d:
        page.get_by_role("link", name="Download as Excel").click()
    assert d.value.suggested_filename == "milaan-to-pay.xlsx"


def test_hold_then_move_back(page):
    go(page, "invoice/001")
    page.get_by_role("button", name="Put on hold").click()
    expect(page.locator(".verdict h2")).to_have_text("On hold")
    expect(page.get_by_role("link", name="Next invoice")).to_be_visible()
    page.get_by_role("button", name="Move back to waiting").click()
    expect(page.get_by_role("button", name="Mark as sent back")).to_be_visible()
    page.get_by_role("button", name="Mark as sent back").click()
    expect(page.locator(".verdict h2")).to_have_text("Marked as sent back")
    page.get_by_role("link", name="Next invoice").click()
    expect(page.get_by_role("heading", name="Your decision")).to_be_visible()


def test_typing_in_a_scan(page, answers):
    ident = next(i for i, a in answers.items() if a["scan"])
    truth = perfect(answers[ident])
    go(page, "invoice/" + ident)
    form = page.locator(".typed form")
    for name, value in truth.model_dump(exclude={"lines", "text_aimed_at_software"}).items():
        form.locator(f"[name={name}]").fill(value or "")
    for i, line in enumerate(truth.lines):
        if i:
            page.get_by_role("button", name="Add an item").click()
        for name, value in line.model_dump().items():
            form.locator(".line:not(.head)").nth(i).locator(f"[data-k={name}]").fill(value or "")
    form.locator("[name=total]").fill("abc")
    page.get_by_role("button", name="Save and check again").click()
    expect(form.locator(".error")).to_contain_text("is not a number")
    form.locator("[name=total]").fill(truth.total)
    page.get_by_role("button", name="Save and check again").click()
    expect(page.locator("main h1", has_text=truth.supplier_name)).to_be_visible()
    expect(page.locator(".findings")).not_to_contain_text("Some fields could not be read")


def test_invoice_text_cannot_run_as_code(page, desk, of_kind):
    from milaan.model import Reading
    ident = of_kind("rounded")
    trick = '<img src=x onerror="document.title=1">'
    desk.correct(ident, Reading.model_validate({**desk.get(ident)["reading"], "supplier_name": trick}))
    go(page, "invoice/" + ident)
    expect(page.locator(".side h1")).to_have_text(trick)
    assert page.locator(".side img").count() == 0 and page.title() != "1"


def test_pointing_at_a_finding_lights_its_circle(page, of_kind):
    go(page, "invoice/" + of_kind("price_above_order"))
    page.locator(".findings li").first.hover()
    expect(page.locator(".mark.lit")).to_have_count(1)


def test_log_and_start_again(page):
    go(page, "log")
    page.get_by_text("Start the practice again").click()
    page.get_by_role("button", name="Clear everything and start again").click()
    expect(page.locator(".queue a").first).to_be_visible(timeout=15000)


def test_keyboard_alone_can_decide(page):
    go(page, "invoice/004")
    page.get_by_role("button", name="Approve for payment").focus()
    page.keyboard.press("Enter")
    expect(page.locator(".verdict h2")).to_have_text("Approved for payment")


def test_the_server_stopping_is_explained(page):
    go(page, "log")
    page.route("**/api/**", lambda r: r.abort())
    page.goto("#/pay")
    expect(page.get_by_text("Milaan isn't running")).to_be_visible()


@pytest.mark.parametrize("size", SIZES)
def test_every_page_fits_and_is_accessible(page, size, of_kind, answers):
    page.set_viewport_size(dict(zip(("width", "height"), SIZES[size])))
    main.desk.decide("004", "approved")
    scan = next(i for i, a in answers.items() if a["scan"])
    for path in ("", "invoice/" + of_kind("bank_changed"), "invoice/" + scan, "invoice/004", "pay", "log", "results"):
        go(page, path)
        page.evaluate("document.querySelectorAll('details').forEach(d => d.open = true)")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), f"{path} is wider than a {size}"
        page.evaluate(AXE)
        found = page.evaluate("axe.run(document, {runOnly: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'best-practice']}).then(r => r.violations.map(v => v.id + ': ' + v.nodes[0].html.slice(0, 160)))")
        assert found == [], f"{path} on {size}: {found}"
    assert page.problems == []
