"""The shared app bar of scorecard v2 in a real browser.

The bar has to look like the site's at every width, its menus have to follow
the scorecard's own theme choice, and all of it has to survive a reload without
a network, which only the real service worker can show.
"""

import os

# Must be set before any Django imports: the test writes through the ORM while
# the live server serves the same database in another thread.
os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"

import pytest
from playwright.sync_api import Page, expect
from test_scorecard_v2_flow import USERNAME, _login, _seed_game_today

pytestmark = [
    pytest.mark.django_db(transaction=True),
    pytest.mark.query_assertion_exempt(
        "browser test: the requests run in the live server thread"
    ),
]

THEMES = {"Hell": "light", "Dunkel": "dark", "Sonne": "sun"}
LOGO_LOADED = "img => img.complete && img.naturalWidth > 0"
# WCAG contrast of an element's text against the menu it sits in.
CONTRAST = """([textSelector, groundSelector]) => {
  const rgb = value => value.match(/[\\d.]+/g).slice(0, 3).map(Number);
  const lum = value => rgb(value).map(c => c / 255)
    .map(c => c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4)
    .reduce((sum, c, i) => sum + c * [0.2126, 0.7152, 0.0722][i], 0);
  const text = lum(getComputedStyle(document.querySelector(textSelector)).color);
  const ground = lum(getComputedStyle(
    document.querySelector(groundSelector)).backgroundColor);
  return (Math.max(text, ground) + 0.05) / (Math.min(text, ground) + 0.05);
}"""


def _open_app(page: Page, live_server) -> None:
    _seed_game_today()
    page.set_viewport_size({"width": 1280, "height": 800})
    _login(page, live_server.url)
    page.goto(f"{live_server.url}/scorecard/v2/")
    expect(page.locator("button.day-card")).to_be_visible(timeout=20000)


def _choose_theme(page: Page, name: str) -> None:
    page.get_by_role("button", name="Konto").click()
    menu = page.get_by_role("dialog", name="Konto")
    menu.get_by_role("button", name=name, exact=True).click()
    page.keyboard.press("Escape")


def test_the_bar_spans_the_window_and_matches_the_site(live_server, page: Page):
    _open_app(page, live_server)

    page.goto(f"{live_server.url}/help/")
    site = page.locator(".ls-bar--desktop")
    brand = page.locator(".ls-bar--desktop .ls-brand").bounding_box()
    site_box = site.bounding_box()
    page.goto(f"{live_server.url}/scorecard/v2/")
    bar = page.locator(".ls-bar--desktop")
    expect(bar).to_be_visible()
    assert bar.bounding_box() == site_box
    assert page.locator(".ls-bar .ls-brand").bounding_box() == brand

    for width, height in ((360, 740), (768, 900), (1280, 800), (2560, 1440)):
        page.set_viewport_size({"width": width, "height": height})
        box = page.locator(".site-header").bounding_box()
        assert (box["x"], box["width"]) == (0, width)
        # The bar changes with the width in React, one frame after the resize.
        page.wait_for_function(
            "width => document.scrollingElement.scrollWidth <= width",
            arg=width,
            timeout=5000,
        )


def test_the_menus_follow_every_theme(live_server, page: Page):
    _open_app(page, live_server)

    for name, theme in THEMES.items():
        _choose_theme(page, name)
        expect(page.locator("html")).to_have_attribute("data-theme", theme)
        page.get_by_role("button", name="Alle Bereiche").click()
        panel = page.get_by_role("dialog", name="Alle Bereiche")
        expect(panel.get_by_role("link", name="Spieltag ansehen")).to_be_visible()
        for text in (".ls-panel__heading", ".ls-panel__list a"):
            assert page.evaluate(CONTRAST, [text, ".ls-panel"]) >= 4.5, (name, text)
        page.keyboard.press("Escape")

        page.get_by_role("button", name="Konto").click()
        menu = page.get_by_role("dialog", name="Konto")
        expect(menu).to_contain_text(USERNAME)
        expect(menu).to_contain_text("official@example.com")
        expect(menu.get_by_role("link", name="Mein Bereich")).to_be_visible()
        for text in (
            ".ls-account__username",
            ".ls-account__email",
            ".ls-account__heading",
        ):
            assert page.evaluate(CONTRAST, [text, ".ls-account"]) >= 4.5, (name, text)
        page.keyboard.press("Escape")


def test_bar_and_theme_survive_a_reload_without_a_network(live_server, page: Page):
    _open_app(page, live_server)
    _choose_theme(page, "Sonne")
    # The worker controls the page once it has installed the offline shell.
    page.evaluate("() => navigator.serviceWorker.ready.then(() => true)")
    page.reload()
    page.wait_for_function("() => navigator.serviceWorker.controller !== null")

    page.context.set_offline(True)
    try:
        page.reload()
        expect(page.locator(".ls-bar--desktop")).to_be_visible(timeout=20000)
        expect(page.locator("html")).to_have_attribute("data-theme", "sun")
        assert page.locator(".site-header").evaluate(
            "el => getComputedStyle(el).backgroundColor"
        ) == ("rgb(22, 41, 75)")
        for logo in page.locator(".ls-brand img").all():
            assert logo.evaluate(LOGO_LOADED)

        page.get_by_role("button", name="Alle Bereiche").click()
        expect(page.get_by_role("status").first).to_contain_text("ohne Verbindung")
        page.keyboard.press("Escape")
        _choose_theme(page, "Dunkel")
        expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    finally:
        page.context.set_offline(False)
