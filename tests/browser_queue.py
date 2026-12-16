"""Run the staff workflow with pytest tests/browser_queue.py."""

import os
from io import BytesIO
from secrets import token_urlsafe

import pytest
from django.core.management import call_command
from PIL import Image
from playwright.sync_api import expect, sync_playwright

from accounts.models import User


@pytest.fixture
def staff(live_server, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    call_command("seed_demo", queue=True)
    call_command("remind_overdue")
    password = token_urlsafe(24)
    for user in User.objects.all():
        user.set_password(password)
        user.save(update_fields=["password"])
    errors = []
    with sync_playwright() as engine:
        browser = engine.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))

        def sign_in(alias, width=1280):
            page = browser.new_page(viewport={"width": width, "height": 940})
            page.set_default_timeout(5000)
            page.on("pageerror", lambda error: errors.append(str(error)))
            if alias == "citizen":
                page.goto(live_server.url + "/reports/")
                page.locator("#login-form input[type=email]").fill(
                    "citizen@example.test"
                )
                page.get_by_label("Password", exact=True).fill(password)
                click(page, "Sign in")
                return page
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
    expect(admin.locator(".reminder")).to_contain_text("Overdue reminder")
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
    expect(worker.get_by_role("button", name="Start work")).to_be_visible()
    expect(worker.locator("#job form")).to_have_count(1)
    fits(worker)
    admin.reload()
    admin.get_by_text("Reassign worker", exact=True).click()
    admin.get_by_label("Field worker").select_option(label="Dev")
    admin.get_by_label("Reason for reassignment").fill("Shift change")
    click(admin, "Save assignment")
    expect(admin.locator("#job dd")).to_contain_text(["Dev"])
    worker.get_by_role("button", name="Start work").click()
    expect(worker.get_by_role("alert")).to_be_visible()
    worker.reload()
    expect(worker.locator(".row")).to_have_count(0)
    click(worker, "Sign out")
    expect(worker.locator("h1")).to_have_text("Staff sign in")

    relief = staff("roads-relief", 320)
    click(relief, "Start work")
    expect(relief.locator("#job .tag")).to_have_text("In progress")
    fits(relief)
    relief.get_by_label("Repair note for the resident").fill("Repainted the crossing.")
    image = BytesIO()
    Image.new("RGB", (12, 8), "green").save(image, format="PNG")
    relief.locator('input[type="file"]').set_input_files(
        {"name": "sample.png", "mimeType": "image/png", "buffer": image.getvalue()}
    )
    click(relief, "Submit repair")
    expect(relief.locator("#job .tag")).to_have_text("Resolved")
    expect(relief.locator(".history")).to_contain_text("Repainted the crossing.")
    expect(relief.get_by_role("link", name="After photo 1")).to_be_visible()
    fits(relief)

    resident = staff("citizen", 320)
    resident.locator(".report-row", has_text="Faded crossing").click()
    expect(resident.locator(".timeline")).to_contain_text("Repainted the crossing.")
    expect(resident.get_by_role("link", name="After photo 1")).to_be_visible()
    expect(resident.locator("body")).not_to_contain_text("Synthetic staff note")
    fits(resident)
    click(resident, "Confirm repair")
    resident.get_by_label("Rating").select_option("4")
    click(resident, "Save rating")
    expect(resident.locator(".notice")).to_contain_text("4/5")
    expect(resident.get_by_text("The problem remains")).to_be_visible()

    admin.get_by_role("link", name="All tickets").click()
    admin.locator(".row", has_text="Faded crossing").click()
    admin.get_by_text("Reopen repair", exact=True).click()
    admin.get_by_label("Reopening reason").fill("One stripe is missing.")
    click(admin, "Return to review")
    expect(admin.locator("#job .tag")).to_have_text("Under review")
    admin.get_by_text("Ticket history", exact=True).click()
    expect(admin.get_by_role("link", name="After photo 1")).to_be_visible()
    relief.reload()
    expect(relief.locator(".row")).to_have_count(0)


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


def test_duplicate_link_and_rejection(staff):
    admin = staff("municipal_admin")
    original = (
        admin.locator(".row", has_text="Streetlight").locator(".number").inner_text()
    )
    admin.get_by_text("Link a duplicate", exact=True).click()
    admin.get_by_label("Original ticket number").fill(original)
    admin.get_by_label("Internal reason for linking").fill("Same junction")
    click(admin, "Mark as duplicate")
    expect(admin.locator("#job .tag")).to_have_text("Duplicate")
    expect(admin.locator("#job")).to_contain_text("Matching report · In progress")
    admin.locator(".row", has_text="Pothole").click()
    click(admin, "Start review")
    admin.get_by_text("Reject report", exact=True).click()
    admin.get_by_label("Rejection reason").fill("Outside the demo area.")
    click(admin, "Confirm rejection")
    expect(admin.locator("#job .tag")).to_have_text("Rejected")
    expect(admin.locator(".history")).to_contain_text("Outside the demo area.")
