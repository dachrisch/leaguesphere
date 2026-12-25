"""The option D site header at desktop and phone width.

Covers opening/closing the "Alle Bereiche" panel and the mobile sheets with
mouse and keyboard, Escape, focus return, focus trapping in the mobile sheets
and the search mount moving into the mobile full-screen search sheet.
Screenshots land in ``test-reports/header-e2e/`` for the CI artifacts.
"""

import os

import pytest
from django.contrib.auth.models import User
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
    assert round(box["height"]) == 64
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
    # The sheet head takes the place of the bar, so nothing jumps.
    assert round(sheet.locator(".ls-sheet__head").bounding_box()["height"]) == 64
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
    head = search_sheet.locator(".ls-sheet__head").bounding_box()
    assert round(head["height"]) == 64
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


PAINT_PILL_JS = """(live) => {
  const pill = document.querySelector(".ls-bar--mobile .ls-ticker");
  pill.dataset.state = live ? "live" : "idle";
  pill.querySelector(".ls-ticker__label").innerHTML =
    '<span class="ls-ticker__word">Live · </span>12';
}"""

# Rects of every visible control, plus the parts of the logo that show.
MOBILE_BAR_JS = """() => {
  const bar = document.querySelector(".ls-bar--mobile");
  const box = (el) => {
    const { left, right, top, bottom, width, height } = el.getBoundingClientRect();
    return { name: el.className, left, right, top, bottom, width, height };
  };
  const brand = box(bar.querySelector(".ls-brand"));
  const shown = (selector) => {
    const part = box(bar.querySelector(selector));
    return part.top < brand.bottom ? part : null;
  };
  return {
    controls: [...bar.querySelectorAll("a, button")]
      .filter((el) => el.offsetWidth > 0)
      .map(box),
    mark: shown(".ls-brand__mark"),
    word: shown(".ls-brand__word"),
    glyph: getComputedStyle(bar.querySelector(".ls-icon-btn i")).fontSize,
  };
}"""


DOUBLE_TEXT_JS = """() => {
  const all = [...document.querySelectorAll(".ls-bar--mobile *")];
  const sizes = all.map((el) => parseFloat(getComputedStyle(el).fontSize));
  all.forEach((el, i) =>
    el.style.setProperty("font-size", `${2 * sizes[i]}px`, "important"));
}"""


@pytest.mark.parametrize("width", [320, 360, 390])
def test_mobile_bar_does_not_scroll_with_double_text_size(page, live_server, width):
    page = _open_help(page, live_server, (width, 844))
    page.evaluate(PAINT_PILL_JS, True)
    page.evaluate(DOUBLE_TEXT_JS)
    _assert_no_horizontal_scroll(page)
    button = page.locator(".ls-bar--mobile .ls-signin")
    text = button.evaluate("""el => {
          const range = document.createRange();
          range.selectNodeContents(el);
          const { left, right } = range.getBoundingClientRect();
          const box = el.getBoundingClientRect();
          return [left - box.left, box.right - right];
        }""")
    assert min(text) >= -0.5, "the text leaves the button"


def _sign_in(page, live_server):
    User.objects.create_user(username="appbar", password="password123")
    page.goto(f"{live_server.url}/login/")
    page.fill('input[name="username"]', "appbar")
    page.fill('input[name="password"]', "password123")
    page.locator('form button[type="submit"]').click()
    page.wait_for_url(lambda url: "/login" not in url, timeout=10000)


@pytest.mark.query_assertion_exempt("browser test: layout only")
@pytest.mark.parametrize("demo", [False, True], ids=["plain", "demo"])
def test_phone_account_menu_opens_below_the_bar(page, live_server, settings, demo):
    settings.DEMO_MODE = demo
    _sign_in(page, live_server)
    page = _open_help(page, live_server, PHONE)
    page.locator(".ls-bar--mobile [data-account-toggle]").click()
    bar = page.locator(".ls-bar--mobile").bounding_box()
    menu = page.locator("#account-nav").bounding_box()
    assert (bar["y"] > 0) == demo
    assert menu["y"] - (bar["y"] + bar["height"]) == pytest.approx(4, abs=1)
    assert menu["x"] == 12 and menu["width"] == PHONE[0] - 24
    page.screenshot(path=f"{SCREENSHOT_DIR}/account-{'demo' if demo else 'plain'}.png")


@pytest.mark.query_assertion_exempt("browser test: logout writes the session")
def test_logout_clears_the_recent_pages(page, live_server):
    _sign_in(page, live_server)
    page = _open_help(page, live_server, DESKTOP)
    read = "() => localStorage.getItem('leaguesphere.omnisearch.recent')"
    page.locator("#ls-omnisearch [role=combobox]").wait_for()
    page.evaluate("""() => localStorage.setItem('leaguesphere.omnisearch.recent',
      '[{"id":"a","label":"Teams","url":"/teammanager/","lang":"de"}]')""")
    page.reload()
    page.locator("#ls-omnisearch [role=combobox]").wait_for()
    assert "Teams" in page.evaluate(read)
    page.locator(".ls-bar--desktop [data-account-toggle]").click()
    with page.expect_navigation():
        page.locator("#logout-form button").click()
    assert page.evaluate(read) == "[]"


@pytest.mark.query_assertion_exempt("browser test: layout only")
@pytest.mark.parametrize("signed_in", [False, True], ids=["guest", "user"])
def test_mobile_bar_fits_at_every_width_with_and_without_the_live_pill(
    page, live_server, signed_in
):
    if signed_in:
        _sign_in(page, live_server)
    page = _open_help(page, live_server, PHONE)
    last = "ls-avatar" if signed_in else "ls-signin"

    for width in (320, 360, 390, 430, 490, 768):
        page.set_viewport_size({"width": width, "height": 844})
        for live in (False, True):
            page.evaluate(PAINT_PILL_JS, live)
            state = f"{width}px, live={live}"
            bar = page.evaluate(MOBILE_BAR_JS)
            controls = bar["controls"]
            names = " ".join(control["name"] for control in controls)
            for name in ("ls-hamburger", "ls-brand", "ls-search-toggle", last):
                assert name in names, state
            assert ("ls-ticker" in names) == live, state

            controls.sort(key=lambda control: control["left"])
            assert controls[0]["left"] >= 0, state
            assert controls[-1]["right"] <= width, state
            for left, right in zip(controls, controls[1:]):
                assert left["right"] <= right["left"] + 0.5, (state, left, right)
            for control in controls:
                assert round(control["height"]) == 48, (state, control)
                assert control["width"] >= 28, (state, control)

            # The ball always shows whole; the wordmark shows whole or not at all.
            assert bar["mark"], state
            brand = next(c for c in controls if c["name"] == "ls-brand")
            for part in filter(None, (bar["mark"], bar["word"])):
                assert part["right"] <= brand["right"] + 0.5, (state, part)
            if bar["word"]:
                ratio = bar["word"]["width"] / bar["word"]["height"]
                assert ratio == pytest.approx(159 / 20, rel=0.02), state
                assert bar["word"]["width"] >= 95, state
            _assert_no_horizontal_scroll(page)

        page.evaluate(PAINT_PILL_JS, False)
        bar = page.evaluate(MOBILE_BAR_JS)
        assert bar["glyph"] == "26px"
        if width >= 390:
            ball, word = (32, 140) if width == 390 else (36, 165)
            assert bar["mark"]["height"] == pytest.approx(ball, abs=0.5)
            assert bar["word"]["width"] == pytest.approx(word, abs=6)


@pytest.mark.parametrize(
    ("scripts", "field"),
    [(True, ".ls-omni__field"), (False, ".ls-omnisearch-fallback")],
    ids=["widget", "no-js"],
)
def test_search_focus_shows_in_forced_colors(browser, live_server, scripts, field):
    context = browser.new_context(
        forced_colors="active",
        java_script_enabled=scripts,
        viewport={"width": DESKTOP[0], "height": DESKTOP[1]},
    )
    page = context.new_page()
    page.goto(f"{live_server.url}/help/")
    frame = page.locator(f"[data-search-desktop] {field}")
    expect(frame).to_be_visible()
    outline = """el => {
      const style = getComputedStyle(el);
      return [style.outlineStyle, style.outlineWidth, style.outlineOffset];
    }"""
    assert frame.evaluate(outline)[0] == "none"
    frame.locator("input").focus()
    assert frame.evaluate(outline) == ["solid", "2px", "2px"]
    assert frame.locator("input").evaluate(outline)[0] == "none"
    context.close()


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
