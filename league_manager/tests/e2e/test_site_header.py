"""The option D site header at desktop and phone width.

Covers opening/closing the "Alle Bereiche" panel and the mobile sheets with
mouse and keyboard, Escape, focus return, focus trapping in the mobile sheets
and the search mount moving into the mobile full-screen search sheet.
Screenshots land in ``test-reports/header-e2e/`` for the CI artifacts.
"""

import os

import pytest
from playwright.sync_api import Page, expect

SCREENSHOT_DIR = "test-reports/header-e2e"
DESKTOP = (1280, 800)
PHONE = (390, 844)

pytestmark = [
    pytest.mark.django_db(transaction=True),
    pytest.mark.query_assertion_exempt(
        "browser test: the requests run in the live server thread"
    ),
]


@pytest.fixture(autouse=True)
def screenshots_dir():
    os.makedirs(SCREENSHOT_DIR, exist_ok=True)


def _open_help(page: Page, live_server, size):
    page.set_viewport_size({"width": size[0], "height": size[1]})
    page.goto(f"{live_server.url}/help/")
    expect(page.locator(".site-header")).to_be_visible()
    return page


def _assert_no_horizontal_scroll(page: Page):
    too_wide = page.evaluate(
        "() => document.documentElement.scrollWidth > "
        "document.documentElement.clientWidth"
    )
    assert not too_wide, "the page scrolls sideways"


def _active_is(page: Page, selector: str) -> bool:
    return page.evaluate(
        "(selector) => document.activeElement === document.querySelector(selector)",
        selector,
    )


def test_desktop_panel_opens_and_closes_with_mouse_and_keyboard(page, live_server):
    page = _open_help(page, live_server, DESKTOP)

    expect(page.locator(".ls-bar--desktop")).to_be_visible()
    expect(page.locator(".ls-bar--mobile")).to_be_hidden()
    box = page.locator(".ls-bar--desktop").bounding_box()
    assert round(box["height"]) == 60
    _assert_no_horizontal_scroll(page)

    toggle = page.locator("[data-panel-toggle]")
    panel = page.locator("#ls-all-areas-panel")
    expect(toggle).to_be_visible()
    expect(toggle).to_have_attribute("aria-expanded", "false")
    expect(panel).to_be_hidden()

    # Mouse opens the panel; focus moves inside it.
    toggle.click()
    expect(panel).to_be_visible()
    expect(toggle).to_have_attribute("aria-expanded", "true")
    expect(page.locator("[data-section]").first).to_be_visible()
    page.screenshot(path=f"{SCREENSHOT_DIR}/desktop-panel.png")

    # Escape closes it and returns focus to the trigger.
    page.keyboard.press("Escape")
    expect(panel).to_be_hidden()
    expect(toggle).to_have_attribute("aria-expanded", "false")
    assert _active_is(page, "[data-panel-toggle]")

    # Keyboard opens it again; the close button closes it with the mouse.
    page.keyboard.press("Enter")
    expect(panel).to_be_visible()
    expect(toggle).to_have_attribute("aria-expanded", "true")
    page.locator("[data-panel-close]").click()
    expect(panel).to_be_hidden()
    expect(toggle).to_have_attribute("aria-expanded", "false")
    assert _active_is(page, "[data-panel-toggle]")


def test_mobile_sheet_and_search_open_close_with_mouse_and_keyboard(page, live_server):
    page = _open_help(page, live_server, PHONE)

    expect(page.locator(".ls-bar--desktop")).to_be_hidden()
    expect(page.locator(".ls-bar--mobile")).to_be_visible()
    box = page.locator(".ls-bar--mobile").bounding_box()
    assert round(box["height"]) == 56
    _assert_no_horizontal_scroll(page)

    toggle = page.locator("[data-sheet-toggle]")
    sheet = page.locator("#ls-all-areas-sheet")
    expect(toggle).to_be_visible()
    expect(toggle).to_have_attribute("aria-expanded", "false")
    expect(sheet).to_be_hidden()

    # Mouse opens the full-screen sheet; focus starts inside it.
    toggle.click()
    expect(sheet).to_be_visible()
    expect(toggle).to_have_attribute("aria-expanded", "true")
    expect(sheet.get_by_text("Mein Bereich")).to_be_visible()
    assert page.evaluate(
        "() => document.querySelector('#ls-all-areas-sheet')"
        ".contains(document.activeElement)"
    )
    page.screenshot(path=f"{SCREENSHOT_DIR}/mobile-sheet.png")

    # Tab and Shift+Tab stay trapped inside the sheet.
    for _ in range(12):
        page.keyboard.press("Tab")
        assert page.evaluate(
            "() => document.querySelector('#ls-all-areas-sheet')"
            ".contains(document.activeElement)"
        )
    page.keyboard.press("Shift+Tab")
    assert page.evaluate(
        "() => document.querySelector('#ls-all-areas-sheet')"
        ".contains(document.activeElement)"
    )

    # Escape closes it and returns focus to the hamburger.
    page.keyboard.press("Escape")
    expect(sheet).to_be_hidden()
    expect(toggle).to_have_attribute("aria-expanded", "false")
    assert _active_is(page, "[data-sheet-toggle]")

    # Keyboard opens it again; the close button closes it with the mouse.
    page.keyboard.press("Enter")
    expect(sheet).to_be_visible()
    expect(toggle).to_have_attribute("aria-expanded", "true")
    page.locator("[data-sheet-close]").click()
    expect(sheet).to_be_hidden()
    expect(toggle).to_have_attribute("aria-expanded", "false")
    assert _active_is(page, "[data-sheet-toggle]")

    # The bar's search icon opens the full-screen search sheet with the same
    # omnisearch mount, focuses the input, and Escape restores the mount.
    search_button = page.locator(".ls-bar--mobile [data-search-trigger]")
    search_sheet = page.locator("#ls-search-sheet")
    search_button.click()
    expect(search_sheet).to_be_visible()
    expect(search_button).to_have_attribute("aria-expanded", "true")
    expect(search_sheet.locator("#ls-omnisearch")).to_be_attached()
    expect(search_sheet.locator("input[name='q']")).to_be_visible()
    assert page.evaluate(
        "() => document.querySelector('#ls-search-sheet')"
        ".contains(document.activeElement)"
    )
    page.screenshot(path=f"{SCREENSHOT_DIR}/mobile-search.png")

    page.keyboard.press("Escape")
    expect(search_sheet).to_be_hidden()
    expect(search_button).to_have_attribute("aria-expanded", "false")
    assert search_button.evaluate("(el) => el === document.activeElement")
    expect(page.locator("[data-search-desktop] #ls-omnisearch")).to_be_attached()

    # Opening search from the mobile sheet keeps the sheet under it; Escape
    # closes search back to the sheet search field.
    toggle.click()
    expect(sheet).to_be_visible()
    sheet_search = sheet.locator("[data-search-trigger]")
    sheet_search.click()
    expect(search_sheet).to_be_visible()
    page.keyboard.press("Escape")
    expect(search_sheet).to_be_hidden()
    expect(sheet).to_be_visible()
    assert sheet_search.evaluate("(el) => el === document.activeElement")
    page.keyboard.press("Escape")
    expect(sheet).to_be_hidden()
    assert _active_is(page, "[data-sheet-toggle]")


def test_mobile_header_fits_at_320_px_even_with_the_live_pill(page, live_server):
    page = _open_help(page, live_server, (320, 844))
    page.evaluate("""() => {
          const pill = document.querySelector(".ls-bar--mobile .ls-ticker");
          if (pill) {
            pill.dataset.state = "live";
          }
        }""")
    expect(page.locator(".ls-bar--mobile")).to_be_visible()
    _assert_no_horizontal_scroll(page)
    page.screenshot(path=f"{SCREENSHOT_DIR}/mobile-320.png")


def test_no_js_search_field_shows_one_focus_frame(browser, live_server):
    context = browser.new_context(
        java_script_enabled=False,
        viewport={"width": DESKTOP[0], "height": DESKTOP[1]},
    )
    page = context.new_page()
    page.goto(f"{live_server.url}/help/")
    form = page.locator("[data-search-desktop] .ls-omnisearch-fallback")
    before = form.bounding_box()
    form.locator("input").focus()

    frame = """el => {
      const style = getComputedStyle(el);
      return [style.borderTopColor, style.borderTopWidth, style.outlineStyle];
    }"""
    assert form.evaluate(frame) == ["rgb(255, 138, 0)", "2px", "none"]
    assert form.locator("input").evaluate(frame)[1:] == ["0px", "none"]
    assert form.bounding_box() == before
    context.close()
