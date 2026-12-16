"""Optional Chromium checks. Run explicitly with pytest tests/browser_citizen.py."""

import os
from io import BytesIO
from secrets import token_urlsafe
from unittest.mock import patch

import pytest
from django.core.management import call_command
from PIL import Image
from playwright.sync_api import expect, sync_playwright

from accounts.models import User
from issues.models import Issue
from notifications.models import Channel, Notification


@pytest.fixture
def citizen_site(live_server, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    call_command("seed_demo", queue=True, map=True)
    password = token_urlsafe(24)
    citizen = User.objects.get(email="citizen@example.test")
    citizen.set_password(password)
    citizen.save(update_fields=["password"])
    issue = Issue.objects.get(title="Pothole near the bus stand")
    Notification.objects.create(
        event=issue.history.last(), recipient=issue.reported_by, channel=Channel.IN_APP
    )
    with sync_playwright() as engine:
        browser = engine.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))

        def open_page(width=1280):
            context = browser.new_context(viewport={"width": width, "height": 820})
            page = context.new_page()
            page.set_default_timeout(6000)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))

            def local_only(route):
                if route.request.url.startswith(live_server.url + "/"):
                    route.continue_()
                else:
                    errors.append(route.request.url)
                    route.abort()

            page.route("**/*", local_only)
            page.errors = errors
            return page

        yield open_page, live_server.url, password
        browser.close()


def sign_in(page, root, password):
    page.goto(root + "/account/")
    page.get_by_label("Email", exact=True).first.fill("citizen@example.test")
    page.get_by_label("Password", exact=True).fill(password)
    page.get_by_role("button", name="Sign in", exact=True).click()
    expect(page.locator("h1")).to_contain_text("Report a local issue")


def attach_photo(page, colour="navy"):
    image = BytesIO()
    Image.new("RGB", (12, 8), colour).save(image, format="PNG")
    page.locator('input[type="file"]').set_input_files(
        {"name": "sample.png", "mimeType": "image/png", "buffer": image.getvalue()}
    )


def test_keyboard_login_map_and_report_flow(citizen_site):
    open_page, root, password = citizen_site
    page = open_page()
    page.goto(root + "/")
    page.keyboard.press("Tab")
    expect(page.locator(".skip")).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.locator("#content")).to_be_focused()
    sign_in(page, root, password)
    page.locator("#content").get_by_role("link", name="Report an issue").click()
    page.get_by_label("Category").select_option("road_damage")
    page.get_by_label("Short title").fill("Synthetic footpath crack")
    page.get_by_label("Details", exact=True).fill(
        "A narrow crack is visible beside the demo bus stop."
    )
    attach_photo(page)
    page.get_by_role("button", name="Choose on map").press("Enter")
    picker = page.frame_locator("#picker iframe")
    expect(picker.locator("#total")).to_have_text("8 public reports nearby")
    picker.locator("#latitude").fill("11.5052")
    picker.locator("#longitude").fill("77.2383")
    expect(picker.locator("#report-here")).to_be_disabled()
    picker.locator("#longitude").press("Enter")
    expect(picker.locator("#street")).to_contain_text("Station Road")
    picker.locator("#report-here").press("Enter")
    expect(page.get_by_label("Latitude")).to_have_value("11.5052")
    expect(page.get_by_label("Longitude")).to_have_value("77.2383")
    expect(page.get_by_label("Nearby landmark")).to_have_value("1 Station Road")
    assert "latitude" not in page.url and "address" not in page.url
    page.locator(".check input").check()
    page.get_by_role("button", name="Review report").press("Enter")
    expect(page.locator("#summary-title")).to_have_text("Synthetic footpath crack")
    expect(page.locator("#summary-photos")).to_have_text("1")
    page.get_by_role("button", name="Edit report").press("Enter")
    page.get_by_role("button", name="Review report").press("Enter")
    page.get_by_role("button", name="Submit report").click()
    expect(page.locator(".detail-head h1")).to_have_text("Synthetic footpath crack")
    expect(page.locator(".timeline")).to_contain_text("Submitted")
    expect(page.get_by_role("link", name="Report photo 1")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not page.errors
    page.context.close()


def test_tamil_phone_layout_and_notifications(citizen_site):
    open_page, root, password = citizen_site
    page = open_page(320)
    sign_in(page, root, password)
    page.goto(root + "/?lang=ta")
    expect(page.locator("html")).to_have_attribute("lang", "ta")
    expect(page.locator("h1")).to_contain_text("நகரப் பிரச்சினை")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert page.locator("nav").evaluate("nav => nav.scrollWidth <= nav.clientWidth")
    page.get_by_role("link", name="புதுப்பிப்புகள்").click()
    expect(page.locator("h1")).to_contain_text("புகார் புதுப்பிப்புகள்")
    unread = page.locator(".update.unread")
    expect(unread).to_have_count(1)
    unread.locator(".mark-read").click()
    expect(unread).to_have_count(0)
    expect(page.locator(".count")).to_have_count(0)
    page.reload()
    expect(unread).to_have_count(0)
    page.goto(root + "/report/?lang=ta")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.goto(root + "/map/?lang=ta")
    expect(page.locator("#total")).to_contain_text("பொது புகார்கள்")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.goto(root + "/privacy/?lang=ta")
    expect(page.locator("h1")).to_contain_text("தகவல்")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not page.errors
    page.context.close()


def test_retry_without_a_photo_returns_the_same_ticket(citizen_site):
    open_page, root, password = citizen_site
    page = open_page(320)
    sign_in(page, root, password)
    page.goto(root + "/report/")
    page.get_by_label("Category").select_option("water_leakage")
    page.get_by_label("Short title").fill("Demo pipe")
    page.get_by_label("Details", exact=True).fill("A small drip at the demo park.")
    page.get_by_label("Latitude").fill("11.51")
    page.get_by_label("Longitude").fill("77.24")
    page.locator(".check input").check()
    receipts = []

    def lose_first_response(route):
        response = route.fetch()
        receipts.append(response.json()["id"])
        if len(receipts) == 1:
            route.abort()
        else:
            route.fulfill(response=response)

    page.route(root + "/api/v1/issues/", lose_first_response)
    for attempt in range(2):
        page.locator(".report-form .primary").click()
        expect(page.locator("#summary-photos")).to_have_text("0")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.locator("#submit").click()
        if not attempt:
            expect(page.locator(".toast")).to_contain_text("Retry")
    expect(page.locator(".detail-head h1")).to_have_text("Demo pipe")
    assert len(receipts) == 2 and receipts[0] == receipts[1]
    assert not page.errors
    page.context.close()


def test_category_suggestion_can_be_applied_and_corrected(citizen_site, settings):
    settings.CIVIC_CATEGORY_MODEL = "demo.pt"
    open_page, root, password = citizen_site
    page = open_page(320)
    sign_in(page, root, password)
    page.goto(root + "/report/")
    page.get_by_label("Short title").fill("Demo water pipe")
    page.get_by_label("Details", exact=True).fill("A drip beside the sample street.")
    page.get_by_label("Latitude").fill("11.51")
    page.get_by_label("Longitude").fill("77.24")
    category = page.get_by_role("combobox", name="Category", exact=True)
    category.select_option("other")
    suggest = page.get_by_role("button", name="Suggest category")
    expect(suggest).to_be_disabled()
    answer = {
        "category": "road_damage",
        "confidence": 0.94,
        "model_version": "test-only",
    }
    with patch("ai_engine.views.suggest", return_value=answer) as predict:
        attach_photo(page)
        predict.assert_not_called()
        suggest.click()
        expect(page.locator("#suggestion")).to_contain_text("Road damage")
        predict.assert_called_once()
    expect(category).to_have_value("other")
    page.get_by_role("button", name="Use suggestion").press("Enter")
    expect(category).to_have_value("road_damage")
    category.select_option("water_leakage")
    page.locator(".check input").check()
    page.get_by_role("button", name="Review report").click()
    expect(page.locator("#summary-category")).to_have_text("Water leakage")
    page.locator("#submit").click()
    expect(page.locator(".detail-layout dl")).to_contain_text("Water leakage")
    assert not page.errors
    page.context.close()


def test_no_model_and_replacing_a_photo_preserve_manual_selection(
    citizen_site, settings
):
    settings.CIVIC_CATEGORY_MODEL = "missing.pt"
    open_page, root, password = citizen_site
    page = open_page(320)
    sign_in(page, root, password)
    page.goto(root + "/report/?lang=ta")
    category = page.locator("select[name=category]")
    category.select_option("other")
    attach_photo(page)
    answer = {
        "category": "road_damage",
        "confidence": 0.84,
        "model_version": "test-only",
    }
    with patch("ai_engine.views.suggest", return_value=answer):
        page.locator("#suggest").click()
        expect(page.locator("#suggestion")).to_contain_text("சாலை சேதம்")
    attach_photo(page, "green")
    expect(page.locator("#apply-suggestion")).to_be_hidden()
    expect(page.locator("input[name=category_hint]")).to_be_disabled()
    page.locator("#suggest").click()
    expect(page.locator("#suggestion")).to_contain_text("பரிந்துரை கிடைக்கவில்லை")
    expect(category).to_have_value("other")
    assert page.locator(".check input").bounding_box()["width"] >= 18
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not page.errors
    page.context.close()


def test_account_codes_and_language_setting(citizen_site, mailoutbox):
    open_page, root, _ = citizen_site
    page = open_page(390)
    email = "signup@example.test"
    page.goto(root + "/account/")
    page.locator("#register-form input").fill(email)
    page.locator("#register-form button").click()
    expect(page.locator("#verify-form textarea")).to_be_focused()
    page.locator("#verify-form textarea").fill(mailoutbox[-1].body.splitlines()[-1])
    page.locator("#verify-form input").fill(token_urlsafe(24))
    page.locator("#verify-form button").click()
    expect(page.locator("#login-form input[type=email]")).to_be_focused()
    page.get_by_text("Forgot password?").click()
    page.locator("#reset-form input").fill(email)
    page.locator("#reset-form button").click()
    expect(page.locator(".toast")).to_contain_text("Check your local")
    assert len(mailoutbox) == 2
    password = token_urlsafe(24)
    page.locator("#reset-confirm-form textarea").fill(
        mailoutbox[-1].body.splitlines()[-1]
    )
    page.locator("#reset-confirm-form input").fill(password)
    page.locator("#reset-confirm-form button").click()
    expect(page.locator("#reset-confirm-form textarea")).to_have_value("")
    page.locator("#login-form input[type=email]").fill(email)
    page.locator("#login-form input[type=password]").fill(password)
    page.locator("#login-form button").click()
    page.get_by_role("link", name="Account").click()
    page.locator("#profile-form select").select_option("ta")
    page.locator("#profile-form button").click()
    expect(page.locator("html")).to_have_attribute("lang", "ta")
    page.locator("#logout").click()
    expect(page.get_by_role("link", name="Sign in").first).to_be_visible()
    assert not page.errors
    page.context.close()
