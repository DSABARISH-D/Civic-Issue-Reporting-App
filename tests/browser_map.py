"""Optional Chromium checks. Run explicitly with pytest tests/browser_map.py."""

import os

import pytest
from django.core.management import call_command
from playwright.sync_api import expect, sync_playwright


@pytest.fixture
def browser(live_server):
    call_command("seed_demo", map=True)
    with sync_playwright() as engine:
        browser = engine.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        yield browser
        browser.close()


@pytest.fixture
def page(browser, live_server):
    context = browser.new_context(viewport={"width": 1280, "height": 900})
    page = context.new_page()
    page.set_default_timeout(5000)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def local_only(route):
        if route.request.url.startswith(live_server.url + "/"):
            route.continue_()
        else:
            errors.append(route.request.url)
            route.abort()

    page.route("**/*", local_only)
    yield page
    context.close()
    assert not errors


def test_gps_needs_a_click_and_uses_a_coarse_search(page, live_server):
    page.context.grant_permissions(["geolocation"])
    page.context.set_geolocation(
        {"latitude": 11.5052, "longitude": 77.2383, "accuracy": 8}
    )
    page.add_init_script("""
        window.gpsCalls = 0;
        const gps = navigator.geolocation;
        const locate = gps.getCurrentPosition.bind(gps);
        gps.getCurrentPosition = (...args) => { window.gpsCalls++; locate(...args); };
    """)
    page.goto(live_server.url + "/map/")
    expect(page.locator("#total")).to_have_text("8 public reports nearby")
    assert page.evaluate("gpsCalls") == 0
    with page.expect_request("**/issues/nearby/**") as request:
        page.locator("#gps").click()
    assert page.evaluate("gpsCalls") == 1
    assert "latitude=11.506&longitude=77.238" in request.value.url
    expect(page.locator("#latitude")).to_have_value("11.505200")
    expect(page.locator("#landmark")).to_contain_text("Bus stand")
    expect(page.locator("#gps-status")).to_contain_text("8 m")


def test_denied_gps_and_manual_pin_on_phone(page, live_server):
    page.set_viewport_size({"width": 320, "height": 720})
    page.context.grant_permissions([])
    page.goto(live_server.url + "/map/")
    expect(page.locator(".cluster")).to_have_count(5)
    for marker in page.locator(".cluster").all():
        box = marker.bounding_box()
        assert 0 <= box["x"] <= 320 - box["width"]
    page.locator("#gps").click()
    expect(page.locator("#gps-status")).to_contain_text("Permission denied")
    page.fill("#latitude", "0")
    page.fill("#longitude", "0")
    page.press("#longitude", "Enter")
    expect(page.locator("#ward")).to_contain_text("Unknown ward")
    expect(page.locator("#map-status")).to_contain_text("Outside")
    expect(page.locator("#total")).to_have_text("0 public reports nearby")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_drag_search_and_filter_map(page, live_server):
    page.goto(live_server.url + "/map/")
    expect(page.locator(".cluster")).to_have_count(5)
    page.get_by_title("3 public reports").click()
    expect(page.locator(".leaflet-popup")).to_contain_text("Road damage (2)")
    page.locator(".leaflet-popup-close-button").click()
    page.select_option("#category", "road_damage")
    expect(page.locator("#total")).to_have_text("2 public reports nearby")
    expect(page.locator(".cluster")).to_have_count(1)
    page.select_option("#status", "under_review")
    expect(page.locator("#total")).to_have_text("0 public reports nearby")
    page.select_option("#status", "")
    page.select_option("#category", "")
    page.select_option("#radius", "500")
    expect(page.locator(".cluster")).to_have_count(0)
    page.fill("#address", "Station Road")
    page.press("#address", "Enter")
    page.locator("#matches button").click()
    expect(page.locator("#landmark")).to_contain_text("Bus stand")
    expect(page.locator("#total")).to_have_text("3 public reports nearby")
    page.locator("#reset").click()
    expect(page.locator("#landmark")).to_contain_text("Town hall")
    pin = page.locator(".pin-icon").bounding_box()
    x, y = pin["x"] + 17, pin["y"] + 17
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 110, y - 55, steps=12)
    page.mouse.up()
    expect(page.locator("#longitude")).not_to_have_value("77.245000")
    assert float(page.input_value("#longitude")) > 77.245
    page.locator("#map").click(position={"x": 115, "y": 175})
    assert float(page.input_value("#longitude")) < 77.245
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_coordinates_work_during_outages(page, live_server):
    page.route("**/leaflet/leaflet.js", lambda route: route.abort())
    page.route("**/locations/**", lambda route: route.fulfill(status=503))
    page.route("**/issues/nearby/**", lambda route: route.fulfill(status=503))
    page.goto(live_server.url + "/map/")
    expect(page.locator("#map-status")).to_contain_text("Map unavailable")
    page.fill("#address", "Market")
    page.press("#address", "Enter")
    expect(page.locator("#matches")).to_contain_text("Search unavailable")
    page.fill("#latitude", "11.52")
    page.press("#latitude", "Enter")
    expect(page.locator("#landmark")).to_have_text("Lookup unavailable")
    expect(page.locator("#total")).to_contain_text("unavailable")
    expect(page.locator("#latitude")).to_have_value("11.520000")
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    page.locator("#copy").click()
    assert page.evaluate("navigator.clipboard.readText()") == "11.52, 77.245"
