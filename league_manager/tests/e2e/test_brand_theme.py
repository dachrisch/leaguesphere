"""The brand theme in a real browser: computed colours, states and sizes.

Contrast is measured from the computed styles of rendered elements, so a rule
that Bootstrap overrides (or that a new class slips past) shows up here. Real
templates are rendered with a small context and served on the live server's
origin; a specimen sheet covers the component variants on one page load.
"""

import re
from pathlib import Path

import pandas as pd
import pytest
from django.conf import settings as django_settings
from django.contrib.auth.models import AnonymousUser
from django.contrib.sessions.backends.signed_cookies import SessionStore
from django.template.loader import render_to_string
from django.test import RequestFactory
from django.utils import timezone
from playwright.sync_api import Page

from gamedays.service.builders import TableContextBuilder
from league_manager.tests.test_brand_theme import BRAND_CSS

NAVY = "rgb(22, 41, 75)"
ORANGE = "rgb(255, 138, 0)"
WHITE = "rgb(255, 255, 255)"
DANGER = "rgb(168, 50, 16)"

# Gitignored, and the CI job that runs this file does not build it.
LIVETICKER_BUNDLE = (
    Path(django_settings.BASE_DIR)
    / "liveticker/static/liveticker/v2/js/liveticker-v2.js"
)

DESKTOP = {"width": 1280, "height": 900}
PHONE = {"width": 390, "height": 844}

pytestmark = [
    pytest.mark.django_db(transaction=True),
    pytest.mark.query_assertion_exempt(
        "browser test: the requests run in the live server thread"
    ),
]

# window.theme: colour maths on computed styles.
HELPERS = """
window.theme = (() => {
  const context = Object.assign(document.createElement("canvas"), { width: 1, height: 1 })
    .getContext("2d", { willReadFrequently: true });
  const rgba = (colour) => {
    context.clearRect(0, 0, 1, 1);
    context.fillStyle = colour;
    context.fillRect(0, 0, 1, 1);
    const [r, g, b, a] = context.getImageData(0, 0, 1, 1).data;
    return [r, g, b, a / 255];
  };
  const over = (top, below) =>
    [0, 1, 2].map((i) => top[i] * top[3] + below[i] * (1 - top[3])).concat(1);
  const luminance = (colour) => {
    const [r, g, b] = colour.slice(0, 3).map((value) => {
      const c = value / 255;
      return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const ratio = (one, other) => {
    const [low, high] = [luminance(one), luminance(other)].sort((a, b) => a - b);
    return (high + 0.05) / (low + 0.05);
  };
  const background = (element) => {
    const layers = [];
    for (let e = element; e; e = e.parentElement) {
      const colour = rgba(getComputedStyle(e).backgroundColor);
      layers.push(colour);
      if (colour[3] > 0.99) break;
    }
    return layers.reduceRight((below, top) => over(top, below), [255, 255, 255, 1]);
  };
  const textContrast = (element) => {
    const behind = background(element);
    return ratio(over(rgba(getComputedStyle(element).color), behind), behind);
  };
  // Every visible element with text of its own that is harder to read than 4.5:1.
  const unreadable = (root) =>
    [root, ...root.querySelectorAll("*")]
      .filter((e) => e.checkVisibility() && !["SCRIPT", "STYLE", "OPTION"].includes(e.tagName))
      .filter((e) => [...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim()))
      .map((e) => [e.className || e.tagName, e.textContent.trim().slice(0, 30), textContrast(e)])
      .filter(([, , contrast]) => contrast < 4.5);
  const lightness = (element) => 116 * Math.cbrt(luminance(background(element))) - 16;
  const outlineContrast = (element) => {
    const style = getComputedStyle(element);
    const inside = parseFloat(style.outlineOffset) < 0;
    return style.outlineStyle === "none"
      ? 0
      : ratio(rgba(style.outlineColor), background(inside ? element : element.parentElement));
  };
  return { unreadable, lightness, outlineContrast, textContrast };
})();
"""

STILL = "*, *::before, *::after { transition: none !important; animation: none !important; }"

SPECIMEN = """
<p>Text <span class="text-muted">muted</span> <a id="link" href="#">Link</a></p>
<button id="main" class="btn btn-primary">Speichern</button>
<button id="success" class="btn btn-success">Genehmigen</button>
<button id="second" class="btn btn-secondary">Bearbeiten</button>
<button id="outline" class="btn btn-outline-primary">Bearbeiten</button>
<button id="chosen" class="btn btn-outline-primary active">2026</button>
<button id="pressed" class="btn btn-primary" aria-pressed="true">Liga</button>
<a id="filter" class="btn btn-primary" data-filter-active href="#">Nur offene</a>
<button id="picker" class="btn btn-primary dropdown-toggle">Saison</button>
<button id="opener" type="button" class="btn btn-danger">Spieltag l&ouml;schen</button>
<a id="cancel" class="btn btn-outline-danger" href="#">Abbrechen</a>
<form><button id="destroy" type="submit" class="btn btn-danger">Endg&uuml;ltig l&ouml;schen</button></form>
<button id="plain" class="btn btn-link">Mehr</button>
<button id="main-off" class="btn btn-primary" disabled>Speichern</button>
<button id="second-off" class="btn btn-outline-secondary" disabled>Leeren</button>
<button id="destroy-off" type="submit" class="btn btn-danger" disabled>L&ouml;schen</button>
<input type="radio" class="btn-check" name="mode" id="mode" checked>
<label id="checked" class="btn btn-outline-secondary" for="mode">Modus</label>
<button id="small" class="btn btn-sm btn-outline-primary">Klein</button>
<input id="small-field" class="form-control form-control-sm" value="Feld">
<div class="input-group input-group-sm">
  <input id="group-field" class="form-control" value="Feld">
  <button id="group-button" class="btn btn-outline-secondary">Suchen</button>
</div>
<input id="field" class="form-control" value="Feld">
<input id="file" type="file" class="form-control">
<button id="inline-link" class="btn btn-link p-0">Text</button>
<div class="card"><div class="card-header"><ul class="nav nav-tabs card-header-tabs">
  <li class="nav-item"><button id="card-tab" class="nav-link active">Punkte</button></li>
  <li class="nav-item"><button class="nav-link">Touchdowns</button></li></ul></div></div>
<div class="card"><div class="card-header"><ul class="nav nav-pills card-header-pills">
  <li class="nav-item"><button id="card-pill" class="nav-link active">Punkte</button></li>
</ul></div></div>
<div class="list-group"><a id="row" class="list-group-item list-group-item-action" href="#">Zeile</a>
<a id="active-row" class="list-group-item list-group-item-action active" href="#">Aktiv
  <small class="text-muted">Vordefiniert</small></a></div>
<table class="table"><tbody><tr><td>
  <a id="table-main" class="btn btn-primary">Zum Spiel</a>
  <button id="table-danger" type="submit" class="btn btn-danger">Abmelden</button>
</td></tr></tbody></table>
<table class="table table-dark"><tbody><tr><td><a id="dark-link" href="#">Link</a></td></tr></tbody></table>
<div id="countdown" class="toast show text-bg-success"><div class="toast-body">
  <div class="progress bg-transparent opacity-50" style="height:3px">
    <div class="progress-bar bg-light" style="width:50%"></div></div></div></div>
""" + "".join(
    f'<span class="badge bg-{name}">{name}</span>'
    f'<span class="badge text-bg-{name}">{name}</span>'
    f'<div class="alert alert-{name}">{name} <a class="alert-link" href="#">Link</a></div>'
    f'<div class="progress"><div class="progress-bar bg-{name}" style="width:90%">50 %</div></div>'
    f'<div class="toast show text-bg-{name}"><div class="toast-body text-white">{name}</div></div>'
    for name in ("primary", "secondary", "success", "danger", "warning", "info")
)


def _open(page: Page, live_server, html: str, size=None) -> Page:
    """Show ``html`` under the live server's origin, so its static files load."""
    url = f"{live_server.url}/brand-theme-page/"
    page.set_viewport_size(size or DESKTOP)
    page.route(url, lambda route: route.fulfill(body=html, content_type="text/html"))
    page.goto(url)
    page.add_style_tag(content=STILL)
    page.evaluate(HELPERS)
    return page


def _render(template: str, context: dict | None = None) -> str:
    request = RequestFactory().get("/brand-theme-page/")
    request.user = AnonymousUser()
    request.session = SessionStore()
    return render_to_string(template, context or {}, request=request)


def _open_specimen(page: Page, live_server, size=None) -> Page:
    _open(page, live_server, _render("404.html"), size)
    page.evaluate(
        """(html) => {
          document.querySelector("main").innerHTML = `<div class="content-section">${html}</div>`;
        }""",
        SPECIMEN,
    )
    return page


def _colours(page: Page, selector: str) -> list[str]:
    """Text, background and border."""
    return page.locator(selector).evaluate("""(element) => {
          const style = getComputedStyle(element);
          return [style.color, style.backgroundColor, style.borderTopColor];
        }""")


def _unreadable(page: Page) -> list:
    return page.evaluate("theme.unreadable(document.querySelector('main'))")


def test_components_have_their_role_colours_and_stay_readable(page, live_server):
    _open_specimen(page, live_server)

    second = [NAVY, WHITE, NAVY]
    chosen = [WHITE, NAVY, NAVY]
    expected = {
        "#main": [NAVY, ORANGE, ORANGE],
        "#success": [NAVY, ORANGE, ORANGE],
        "#second": second,
        "#outline": second,
        "#picker": second,
        "#table-main": second,
        "#chosen": chosen,
        "#pressed": chosen,
        "#filter": chosen,
        "#checked": chosen,
        "#opener": [DANGER, WHITE, DANGER],
        "#cancel": [DANGER, WHITE, DANGER],
        "#table-danger": [DANGER, WHITE, DANGER],
        "#destroy": [WHITE, DANGER, DANGER],
    }
    assert {name: _colours(page, name) for name in expected} == expected
    assert _colours(page, "#main-off")[1] != _colours(page, "#main")[1]
    assert _colours(page, "#countdown .progress-bar")[1] == NAVY
    assert _colours(page, "#dark-link")[0] == WHITE
    assert _colours(page, "#card-tab")[:2] == [WHITE, NAVY]
    assert _colours(page, "#card-pill")[:2] == [WHITE, NAVY]
    assert _unreadable(page) == []


def test_hover_and_keyboard_focus_stay_visible(page, live_server):
    _open_specimen(page, live_server)
    ids = [
        "link", "main", "success", "second", "outline", "chosen", "pressed", "filter",
        "picker", "opener", "cancel", "destroy", "plain", "card-tab", "row", "active-row",
        "dark-link",
    ]  # fmt: skip

    for name in ids:
        page.locator(f"#{name}").hover()
        contrast = page.locator(f"#{name}").evaluate("theme.textContrast")
        assert contrast >= 4.5, f"{name} on hover"

    page.mouse.move(0, 0)
    page.locator("#link").evaluate("(element) => element.focus()")
    seen = {}
    for _ in range(60):
        focused = page.evaluate("""() => {
              const e = document.activeElement;
              return [e.id, theme.outlineContrast(e), theme.textContrast(e)];
            }""")
        seen[focused[0]] = focused[1:]
        page.keyboard.press("Tab")
    for name in [*ids, "field", "small-field"]:
        ring, text = seen[name]
        assert ring >= 3, f"{name}: focus ring {ring:.2f}:1"
        assert text >= 4.5, f"{name}: text on focus {text:.2f}:1"


def test_controls_are_touch_sized_on_a_phone(page, live_server):
    _open_specimen(page, live_server, PHONE)

    def height(name):
        return page.locator(name).evaluate("(e) => e.getBoundingClientRect().height")

    for name in ("#main", "#cancel", "#destroy", "#field", "#file"):
        assert height(name) == pytest.approx(48, abs=1), name
    for name in ("#small", "#small-field", "#group-field", "#group-button"):
        assert height(name) == pytest.approx(44, abs=1), name
    assert height("#inline-link") < 30, "a link inside text keeps its line height"


def test_table_tie_groups_differ_and_stay_readable(page, live_server):
    groups = len(TableContextBuilder.GROUP_CLASSES)
    table = pd.DataFrame(
        [
            {"rank": i, "standing": str(i), "team__description": f"Team {i}"}
            | {"team__formerly": "Altname", "pf": 10, "pa": 7, "diff": 3, "wins": 1}
            for i in range(groups)
        ]
    )
    html = _render("404.html").replace(
        "</main>",
        _render(
            "leaguetable/league_table.html",
            {"info": TableContextBuilder.build(table)},
        )
        + "</main>",
    )
    _open(page, live_server, html)

    rows = page.locator("tbody tr")
    rows.evaluate_all("""(rows) => rows.forEach((row) =>
          row.cells[1].insertAdjacentHTML("beforeend", '<a href="#">Team</a>'))""")
    lightness = rows.evaluate_all(
        "(rows) => rows.map((row) => theme.lightness(row.cells[0]))"
    )

    assert len(lightness) == groups
    # Neighbours need a difference in lightness, not only in hue.
    steps = [abs(a - b) for a, b in zip(lightness, lightness[1:] + lightness[:1])]
    assert min(steps) >= 5, [round(value) for value in lightness]
    backgrounds = rows.evaluate_all(
        "(rows) => rows.map((row) => getComputedStyle(row.cells[0]).backgroundColor)"
    )
    assert len(set(backgrounds)) == groups
    assert _unreadable(page) == []
    page.locator("tbody tr a").nth(2).hover()
    assert _unreadable(page) == []


@pytest.mark.parametrize("kind", ["entry", "game"])
def test_confirm_page_sets_the_destructive_button_apart(page, live_server, kind):
    today = timezone.localdate()
    context = {
        "entry": {
            "entry": {"date": today, "number_games": 3, "official_id": 1},
        },
        "game": {"game": {"pk": 1, "gameday": {"date": today}}, "next_url": "/"},
    }[kind]
    _open(
        page,
        live_server,
        _render("officials/selfservice/delete_confirm.html", context),
    )

    assert _colours(page, "main form button") == [WHITE, DANGER, DANGER]
    assert _colours(page, "main form a.btn") == [NAVY, WHITE, NAVY]
    assert _unreadable(page) == []


def test_widgets_with_their_own_look_are_not_restyled(page, live_server, settings):
    """Header, omnisearch, liveticker v2 and chat: same styles without the theme.

    The liveticker joins in only where its bundle has been built.
    """
    widgets = [".site-header", "#ls-omnisearch", "#help-chat"]
    if LIVETICKER_BUNDLE.exists():
        widgets.append("#liveticker-v2-app")
    settings.CHAT_AGENT_ENABLED = True
    tokens = re.search(r":root \{.*?\n\}", BRAND_CSS, re.DOTALL).group(0)
    fonts = BRAND_CSS.splitlines()[0]
    untouched = re.sub(r"--ls-muted: [^;]+", "--ls-muted: #5B6B80", tokens)
    sample = (
        "<h1>Titel</h1><h3>Titel</h3><a href='#'>Link</a><button>Knopf</button>"
        "<button class='btn btn-primary btn-sm'>Knopf</button><input class='form-control'>"
    )

    def styles():
        page.goto(f"{live_server.url}/liveticker/v2/", wait_until="networkidle")
        page.add_style_tag(content=STILL)
        return page.evaluate(
            """([sample, widgets]) => Object.fromEntries(
              widgets.map((name) => {
                const root = document.querySelector(name);
                const added = document.createElement("div");
                if (["#help-chat", "#liveticker-v2-app"].includes(name)) {
                  added.innerHTML = name === "#help-chat"
                    ? sample
                    : sample.replace(/<button class.*/, "");
                  root.append(added);
                }
                return [name, [root, ...root.querySelectorAll("*")].map((element) => {
                  const style = getComputedStyle(element);
                  return [element.tagName + "." + element.className,
                    [...style].filter((p) => !p.startsWith("--"))
                      .map((p) => `${p}: ${style.getPropertyValue(p)}`)];
                })];
              }))""",
            [sample, widgets],
        )

    page.set_viewport_size(DESKTOP)
    themed = styles()
    page.route(
        "**/league_manager/css/brand.css",
        lambda route: route.fulfill(
            body=f"{fonts}\n{untouched}", content_type="text/css"
        ),
    )
    plain = styles()

    for name, elements in plain.items():
        assert len(elements) > 1, name
        assert [tag for tag, _ in themed[name]] == [tag for tag, _ in elements]
        changed = [
            (tag, sorted(set(now) - set(before)))
            for (tag, now), (_, before) in zip(themed[name], elements)
            if now != before
        ]
        assert changed == [], name
