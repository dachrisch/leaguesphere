"""The designer shows the site header once, and its toolbar right below it."""

import os

os.environ.setdefault("DJANGO_ALLOW_ASYNC_UNSAFE", "true")

import pytest
from django.contrib.auth.models import User
from playwright.sync_api import Page, expect

DESIGNER_URL = "/gamedays/gameday/design/"
SCREENSHOT_DIR = "test-reports/header-e2e"

pytestmark = [
    pytest.mark.django_db(transaction=True),
    pytest.mark.query_assertion_exempt(
        "browser test: the requests run in the live server thread"
    ),
]


@pytest.fixture
def designer(page: Page, live_server):
    os.makedirs(SCREENSHOT_DIR, exist_ok=True)
    User.objects.create_superuser(
        username="appbar", password="password123", email="appbar@test.com"
    )
    page.goto(f"{live_server.url}/login/")
    page.fill('input[name="username"]', "appbar")
    page.fill('input[name="password"]', "password123")
    page.locator('form button[type="submit"]').click()
    page.wait_for_url(lambda url: "/login" not in url, timeout=10000)
    return page


@pytest.mark.parametrize(
    ("name", "width", "height", "bar"),
    [("phone", 390, 844, 64), ("desktop", 1280, 800, 60)],
)
def test_one_app_bar_with_the_toolbar_directly_below(
    designer, live_server, name, width, height, bar
):
    designer.set_viewport_size({"width": width, "height": height})
    designer.goto(f"{live_server.url}{DESIGNER_URL}")
    toolbar = designer.get_by_test_id("app-toolbar")
    expect(toolbar).to_be_visible(timeout=15000)
    designer.screenshot(path=f"{SCREENSHOT_DIR}/designer-{name}.png")

    expect(designer.locator('img[src*="logo-wordmark"]:visible')).to_have_count(1)
    header = designer.locator(".site-header").bounding_box()
    assert round(header["height"]) == bar
    assert abs(toolbar.bounding_box()["y"] - (header["y"] + header["height"])) <= 1


def test_language_switch_changes_the_whole_page_and_keeps_the_current_url(
    designer, live_server
):
    designer.set_viewport_size({"width": 1280, "height": 800})
    designer.goto(f"{live_server.url}{DESIGNER_URL}")
    expect(designer.get_by_test_id("app-toolbar")).to_be_visible(timeout=15000)

    expect(designer.locator("html")).to_have_attribute("lang", "en")

    # Client-side navigation: the server-rendered `next` still names the URL
    # of the page load.
    designer.evaluate("() => history.pushState({}, '', '?from=spa')")
    designer.locator(".ls-bar--desktop [data-account-toggle]").click()
    designer.locator('#account-nav [data-language-switcher] [hreflang="de"]').click()

    designer.wait_for_url(f"**{DESIGNER_URL}?from=spa", timeout=15000)
    expect(designer.locator("html")).to_have_attribute("lang", "de")
    expect(designer.locator("[data-panel-toggle]")).to_contain_text("Alle Bereiche")
    expect(designer.get_by_test_id("app-toolbar")).to_contain_text(
        "Spieltags-Designer", timeout=15000
    )
