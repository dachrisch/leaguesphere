"""Playwright e2e for the omnisearch widget against the Vite dev server.

The API is mocked via route interception (no Django/DB involved) so the same
file runs fast locally:

    OMNISEARCH_E2E=1 uv run pytest omnisearch/tests/e2e/test_omnisearch.py --ds=test_settings -q

It covers the desktop combobox at 1280 px (groups, keyboard, navigation,
no-hits, POST item) and the mobile full-screen layout at 390 px (16 px input,
48 px rows, Abbrechen, no horizontal scroll).
"""

import json
import os
import shutil
import signal
import socket
import subprocess
import time
import urllib.request
from io import BytesIO
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from PIL import Image
from playwright.sync_api import sync_playwright

if shutil.which("node"):
    os.environ.setdefault("PLAYWRIGHT_NODEJS_PATH", shutil.which("node") or "")

pytestmark = pytest.mark.skipif(
    os.environ.get("OMNISEARCH_E2E") != "1",
    reason="browser e2e: set OMNISEARCH_E2E=1 to run against the Vite dev server",
)

APP_DIR = Path(__file__).resolve().parents[2]
SITE_HEADER_CSS = (
    APP_DIR.parent / "league_manager/static/league_manager/css/site_header.css"
)
DESKTOP = (1280, 800)
PHONE = (390, 844)
WIDE_PHONE = (490, 900)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(scope="module")
def vite_url():
    npm = shutil.which("npm")
    if not npm or not (APP_DIR / "node_modules").is_dir():
        pytest.skip("omnisearch e2e needs npm and omnisearch/node_modules")
    port = _free_port()
    proc = subprocess.Popen(
        [
            npm,
            "run",
            "dev",
            "--",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--strictPort",
            "--bypass-lock",
        ],
        cwd=APP_DIR,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
    )
    url = f"http://127.0.0.1:{port}/"
    deadline = time.time() + 30
    ready = False
    while time.time() < deadline:
        if proc.poll() is not None:
            break
        try:
            with urllib.request.urlopen(url, timeout=1) as response:
                if response.status == 200:
                    ready = True
                    break
        except OSError:
            time.sleep(0.2)
    if not ready:
        output = ""
        if proc.poll() is not None and proc.stdout:
            output = proc.stdout.read()
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        pytest.fail(f"Vite dev server did not start:\n{output}")
    yield url
    try:
        os.killpg(proc.pid, signal.SIGTERM)
        proc.wait(timeout=5)
    except ProcessLookupError:
        pass
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)


@pytest.fixture(scope="module")
def browser_type_launch_args():
    executable = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE")
    return {"executable_path": executable} if executable else {}


@pytest.fixture(scope="module")
def browser(vite_url, browser_type_launch_args):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, **browser_type_launch_args)
        yield browser
        browser.close()


@pytest.fixture
def page(browser):
    context = browser.new_context(locale="de-DE")
    page = context.new_page()
    yield page
    context.close()


DRAGONS_GROUPS = [
    {
        "key": "pages",
        "label": "Seiten",
        "items": [
            {
                "id": "spieltage-overview",
                "kind": "page",
                "label": "Übersicht",
                "sublabel": "Spieltage",
                "url": "/gamedays/",
                "method": "get",
            }
        ],
    },
    {
        "key": "actions",
        "label": "Aktionen",
        "items": [
            {
                "id": "action-switch-season",
                "kind": "action",
                "label": "Saison wechseln",
                "sublabel": "Aktionen",
                "url": "/gamedays/",
                "method": "get",
            }
        ],
    },
    {
        "key": "entities",
        "label": "Spieltage & Teams",
        "items": [
            {
                "id": "team-7",
                "kind": "team",
                "label": "Zenith Dragons",
                "sublabel": "Team",
                "url": "/teams/7/",
                "method": "get",
            },
            {
                "id": "gameday-9",
                "kind": "gameday",
                "label": "Dragons Cup",
                "sublabel": "15.06.2026 · Testliga",
                "url": "/gamedays/9/",
                "method": "get",
            },
        ],
    },
    {
        "key": "account",
        "label": "Konto",
        "items": [
            {
                "id": "account-help",
                "kind": "account",
                "label": "Hilfe",
                "sublabel": "Konto",
                "url": "/help/",
                "method": "get",
            }
        ],
    },
]

LOGOUT_GROUPS = [
    {
        "key": "account",
        "label": "Konto",
        "items": [
            {
                "id": "account-logout",
                "kind": "account",
                "label": "Abmelden",
                "sublabel": "Konto",
                "url": "/logout/",
                "method": "post",
            }
        ],
    }
]


def _mock_api(page):
    def handle(route):
        query = parse_qs(urlparse(route.request.url).query).get("q", [""])[0]
        if query == "nix":
            body = {"query": query, "groups": [], "total": 0}
        elif query == "logout":
            body = {"query": query, "groups": LOGOUT_GROUPS, "total": 1}
        else:
            groups = DRAGONS_GROUPS
            body = {
                "query": query,
                "groups": groups,
                "total": sum(len(group["items"]) for group in groups),
            }
        route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(body),
        )

    page.route("**/api/nav/search/**", handle)


def test_desktop_omnisearch_combobox_groups_keyboard_and_navigation(page, vite_url):
    page.set_viewport_size({"width": DESKTOP[0], "height": DESKTOP[1]})
    _mock_api(page)
    page.goto(vite_url)

    search = page.get_by_role("combobox")
    search.wait_for(state="visible")
    assert search.get_attribute("aria-expanded") == "false"
    assert search.get_attribute("placeholder") == (
        "Suchen: Seiten, Teams, Spieltage, Aktionen"
    )
    assert page.locator(".ls-omni__cancel").is_hidden()

    search.fill("dragons")
    page.get_by_role("option", name="Zenith Dragons Team").wait_for(state="visible")
    for chip in ("Seiten", "Aktionen", "Spieltage & Teams", "Konto"):
        assert page.locator(".ls-omni__chip", has_text=chip).first.is_visible()
    assert page.get_by_text(
        "↑↓ auswählen · ↵ öffnen · Esc schließen · 5 Treffer"
    ).is_visible()
    options = page.get_by_role("option")
    assert options.count() == 5
    assert options.nth(0).get_attribute("aria-selected") == "true"
    assert search.get_attribute("aria-activedescendant") == options.nth(
        0
    ).get_attribute("id")

    search.press("ArrowDown")
    assert options.nth(1).get_attribute("aria-selected") == "true"
    search.press("ArrowUp")
    assert options.nth(0).get_attribute("aria-selected") == "true"

    # Escape closes the panel, Ctrl+K reopens and focuses the field.
    search.press("Escape")
    assert search.get_attribute("aria-expanded") == "false"
    page.mouse.click(5, 700)
    page.keyboard.press("Control+k")
    assert page.evaluate(
        "() => document.activeElement === document.querySelector('[role=combobox]')"
    )
    page.wait_for_function(
        "() => document.querySelector('[role=combobox]')"
        ".getAttribute('aria-expanded') === 'true'"
    )

    search.fill("dragons")
    page.get_by_role("option", name="Zenith Dragons Team").wait_for(state="visible")
    search.press("Enter")
    page.wait_for_url("**/gamedays/")
    stored = page.evaluate(
        "() => JSON.parse(localStorage.getItem('leaguesphere.omnisearch.recent') || '[]')"
    )
    assert stored[0] == {
        "id": "spieltage-overview",
        "label": "Übersicht",
        "url": "/gamedays/",
        "lang": "de",
    }


def test_desktop_no_hits_and_post_item(page, vite_url):
    page.set_viewport_size({"width": DESKTOP[0], "height": DESKTOP[1]})
    _mock_api(page)
    posted = []

    def logout_route(route):
        posted.append(route.request.post_data)
        route.fulfill(
            status=200, content_type="text/html", body="<html><body>bye</body></html>"
        )

    page.route("**/logout/", logout_route)
    page.goto(vite_url)

    search = page.get_by_role("combobox")
    search.fill("nix")
    page.get_by_text("Keine Treffer für „nix“").wait_for(state="visible")
    assert page.get_by_text("Sieh in „Alle Bereiche“ nach.").is_visible()

    search.fill("logout")
    page.get_by_role("option", name="Abmelden Konto").wait_for(state="visible")
    page.get_by_role("option", name="Abmelden Konto").click()
    page.wait_for_url("**/logout/")
    assert len(posted) == 1
    assert "csrfmiddlewaretoken=dev" in (posted[0] or "")


def test_mobile_omnisearch_layout_and_abbrechen(page, vite_url):
    page.set_viewport_size({"width": PHONE[0], "height": PHONE[1]})
    _mock_api(page)
    page.goto(vite_url)
    page.evaluate(
        "() => document.querySelector('[data-search-close]')"
        ".addEventListener('click', () => { document.body.dataset.closed = '1'; })"
    )

    search = page.get_by_role("combobox")
    search.wait_for(state="visible")
    cancel = page.get_by_role("button", name="Abbrechen")
    assert cancel.is_visible()
    assert page.locator(".ls-omni__hint").is_hidden()
    font_size = search.evaluate("el => getComputedStyle(el).fontSize")
    assert font_size == "16px"

    search.fill("dragons")
    option = page.get_by_role("option", name="Dragons Cup 15.06.2026 · Testliga")
    option.wait_for(state="visible")
    assert page.locator(".ls-omni__footer").is_hidden()
    row_height = option.bounding_box()["height"]
    assert row_height >= 48
    assert not page.evaluate(
        "() => document.documentElement.scrollWidth > "
        "document.documentElement.clientWidth"
    )

    cancel.click()
    assert page.locator("body").get_attribute("data-closed") == "1"
    page.wait_for_function(
        "() => document.querySelector('[role=combobox]')"
        ".getAttribute('aria-expanded') === 'false'"
    )


# Every element that shows the focus orange (#ff8a00) as a border or outline.
ORANGE_FRAMES_JS = """() => [...document.querySelectorAll('*')].filter((el) => {
  const style = getComputedStyle(el);
  const orange = (side) =>
    style[`${side}Color`] === 'rgb(255, 138, 0)' &&
    style[`${side}Style`] !== 'none' &&
    parseFloat(style[`${side}Width`]) > 0;
  return ['outline', 'borderTop', 'borderRight', 'borderBottom', 'borderLeft']
    .some(orange);
}).map((el) => el.className)"""


def _open_in_site_header(page, vite_url, size):
    """Load the widget the way a page does: inside the styled site header."""
    page.set_viewport_size({"width": size[0], "height": size[1]})
    _mock_api(page)
    page.goto(vite_url)
    page.get_by_role("combobox").wait_for(state="visible")
    page.evaluate("() => document.body.classList.add('site-header')")
    page.add_style_tag(path=str(SITE_HEADER_CSS))


@pytest.mark.parametrize("size", [PHONE, WIDE_PHONE, DESKTOP])
def test_open_search_shows_exactly_one_orange_frame(page, vite_url, size):
    _open_in_site_header(page, vite_url, size)
    field = page.locator(".ls-omni__field")
    before = field.bounding_box()
    input_before = page.get_by_role("combobox").bounding_box()

    page.get_by_role("combobox").click()

    assert page.evaluate(ORANGE_FRAMES_JS) == ["ls-omni__field"]
    style = field.evaluate("""el => {
          const style = getComputedStyle(el);
          return [style.borderTopWidth, style.outlineStyle];
        }""")
    assert style == ["2px", "none"]
    assert field.bounding_box() == before
    assert page.get_by_role("combobox").bounding_box() == input_before


RECENT_KEY = "leaguesphere.omnisearch.recent"
RECENTS = [
    {"id": "a", "label": "Teams", "url": "/teammanager/", "lang": "de"},
    {"id": "b", "label": "Vereinskarte", "url": "/venues/map/", "lang": "de"},
    {"id": "c", "label": "Hilfe", "url": "/help/", "lang": "de"},
]


def _luminance(rgb):
    channels = [value / 255 for value in rgb]
    linear = [
        value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
        for value in channels
    ]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast(first, second):
    high, low = sorted((_luminance(first), _luminance(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


@pytest.mark.parametrize("size", [PHONE, WIDE_PHONE, DESKTOP])
def test_recents_open_calm_and_arrow_keys_mark_without_a_frame(page, vite_url, size):
    page.add_init_script(
        f"localStorage.setItem('{RECENT_KEY}', {json.dumps(json.dumps(RECENTS))})"
    )
    _open_in_site_header(page, vite_url, size)
    search = page.get_by_role("combobox")
    search.click()
    options = page.get_by_role("option")
    assert options.count() == 3
    assert page.get_by_role("option", selected=True).count() == 0
    assert page.evaluate(ORANGE_FRAMES_JS) == ["ls-omni__field"]

    options.nth(1).hover()
    assert page.get_by_role("option", selected=True).count() == 0

    search.press("ArrowUp")
    assert options.nth(2).get_attribute("aria-selected") == "true"
    assert page.evaluate(ORANGE_FRAMES_JS) == ["ls-omni__field"]

    # The bar must stand out from the row: compare the painted pixels.
    row = options.nth(2).bounding_box()
    shot = Image.open(BytesIO(page.screenshot())).convert("RGB")
    middle = round(row["y"] + row["height"] / 2)
    bar = shot.getpixel((round(row["x"] + 3), middle))
    background = shot.getpixel((round(row["x"] + 8), middle))
    assert _contrast(bar, background) >= 3


def test_tapping_leaves_no_hover_highlight(browser, vite_url):
    context = browser.new_context(
        locale="de-DE",
        has_touch=True,
        is_mobile=True,
        viewport={"width": 390, "height": 844},
    )
    page = context.new_page()
    page.add_init_script(
        f"localStorage.setItem('{RECENT_KEY}', {json.dumps(json.dumps(RECENTS))})"
    )
    _open_in_site_header(page, vite_url, PHONE)
    page.get_by_role("combobox").tap()
    option = page.get_by_role("option").nth(1)
    option.evaluate(
        "el => el.addEventListener('click', (event) => event.stopPropagation())"
    )
    option.tap()
    assert option.evaluate("el => getComputedStyle(el).backgroundColor") == (
        "rgba(0, 0, 0, 0)"
    )
    assert option.get_attribute("aria-selected") == "false"
    context.close()


@pytest.mark.parametrize("lang", ["de", "en"])
def test_phone_placeholder_fits_next_to_abbrechen(page, vite_url, lang):
    page.route(
        vite_url,
        lambda route: route.fulfill(
            response=(response := route.fetch()),
            body=response.text().replace('<html lang="de">', f'<html lang="{lang}">'),
        ),
    )
    _open_in_site_header(page, vite_url, (360, 740))
    room = page.get_by_role("combobox").evaluate("""el => {
          const style = getComputedStyle(el);
          const context = document.createElement('canvas').getContext('2d');
          context.font = `${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
          return el.clientWidth - context.measureText(el.placeholder).width;
        }""")
    assert page.locator("html").get_attribute("lang") == lang
    assert room >= 8


def test_abbrechen_has_its_own_keyboard_focus_ring(page, vite_url):
    _open_in_site_header(page, vite_url, PHONE)
    page.get_by_role("combobox").click()
    page.keyboard.press("Tab")
    cancel = page.get_by_role("button", name="Abbrechen")
    assert cancel.evaluate("el => el === document.activeElement")
    assert page.evaluate(ORANGE_FRAMES_JS) == ["ls-omni__cancel"]
