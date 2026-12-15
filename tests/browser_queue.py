"""Run the staff workflow with pytest tests/browser_queue.py."""

import os
from secrets import token_urlsafe

import pytest
from django.core.management import call_command
from playwright.sync_api import expect, sync_playwright

from accounts.models import User


@pytest.fixture
def staff(live_server):
    call_command("seed_demo", queue=True)
    password = token_urlsafe(24)
    for user in User.objects.exclude(role=User.Role.CITIZEN):
        user.set_password(password)
        user.save(update_fields=["password"])
    errors = []
    with sync_playwright() as engine:
        browser = engine.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))

        def sign_in(alias, width=1280):
            page = browser.new_page(viewport={"width": width, "height": 940})
            page.set_default_timeout(5000)
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(live_server.url + "/queue/")
            page.get_by_label("Email").fill(alias + "@example.test")
            page.get_by_label("Password").fill(password)
            click(page, "Sign in")
            expect(page.get_by_role("button", name="Sign out")).to_be_visible()
            return page

        yield sign_in
        browser.close()
    assert not errors


def click(page, name):
    with page.expect_navigation():
        page.get_by_role("button", name=name, exact=True).click()


def fits(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_route_assign_and_replace(staff):
    admin = staff("municipal_admin")
    expect(admin.locator(".row")).to_have_count(4)
    expect(admin.locator("#job h2")).to_have_text("Faded crossing by the market")
    fits(admin)
    admin.get_by_role("link", name="Overdue", exact=True).click()
    expect(admin.locator(".row")).to_have_count(1)
    expect(admin.locator("select[name=department_id] option:checked")).to_have_text(
        "Roads"
    )
    click(admin, "Save route")
    expect(admin.locator("#job")).to_contain_text("Roads")
    other = staff("officer")
    expect(other.locator(".row")).to_have_count(1)
    expect(other.locator("body")).not_to_contain_text("Faded crossing")
    officer = staff("roads-officer", 320)
    fits(officer)
    officer.get_by_label("Internal review note").fill("Synthetic staff note")
    click(officer, "Verify report")
    expect(officer.locator("#job .tag")).to_have_text("Verified")
    fits(officer)
    officer.get_by_label("Field worker").select_option(label="Anu")
    click(officer, "Save assignment")
    expect(officer.locator("#job .tag")).to_have_text("Assigned")
    expect(officer.locator("#job")).not_to_contain_text("Reassign worker")
    worker = staff("roads-worker", 390)
    expect(worker.locator("#job")).to_contain_text("Faded crossing")
    expect(worker.locator("#job form")).to_have_count(0)
    fits(worker)
    admin.reload()
    admin.get_by_text("Reassign worker", exact=True).click()
    admin.get_by_label("Field worker").select_option(label="Dev")
    admin.get_by_label("Reason for reassignment").fill("Shift change")
    click(admin, "Save assignment")
    expect(admin.locator("#job dd")).to_contain_text(["Dev"])
    worker.reload()
    expect(worker.locator(".row")).to_have_count(0)
    click(worker, "Sign out")
    expect(worker.locator("h1")).to_have_text("Staff sign in")


def test_queue_filters_and_stale_edit(staff):
    admin = staff("municipal_admin", 320)
    fits(admin)
    admin.get_by_role("button", name="Filters", exact=True).click()
    admin.locator(".filters select[name=category]").select_option("road_damage")
    fits(admin)
    click(admin, "Apply filters")
    expect(admin.locator(".row")).to_have_count(1)
    expect(admin.locator("#job h2")).to_contain_text("Pothole")
    click(admin, "Start review")
    expect(admin.locator("#job .tag")).to_have_text("Under review")
    fits(admin)
    other = staff("municipal_admin")
    other.get_by_role("link", name="Pothole", exact=False).click()
    expect(other.locator("#job h2")).to_contain_text("Pothole")
    admin.get_by_label("Deadline in IST").fill("2035-03-01T12:30")
    click(admin, "Save route")
    expect(admin.locator("#job")).to_contain_text("01 Mar 2035, 12:30 IST")
    other.get_by_role("button", name="Save route").click()
    expect(other.get_by_role("alert")).to_contain_text("Refresh the queue")
