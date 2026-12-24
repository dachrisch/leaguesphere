"""The brand theme on real pages: button roles and touch-sized fields."""

import pytest
from playwright.sync_api import Page

NAVY = "rgb(22, 41, 75)"
ORANGE = "rgb(255, 138, 0)"
WHITE = "rgb(255, 255, 255)"
DANGER = "rgb(168, 50, 16)"

pytestmark = [
    pytest.mark.django_db(transaction=True),
    pytest.mark.query_assertion_exempt(
        "browser test: the requests run in the live server thread"
    ),
]


def _open_login(page: Page, live_server, width: int) -> Page:
    page.set_viewport_size({"width": width, "height": 844})
    page.goto(f"{live_server.url}/login/")
    return page


def _button_colours(page: Page, css_class: str) -> list[str]:
    """Text, background and border of a button added to the page's content."""
    return page.evaluate(
        """(cssClass) => {
          const button = document.createElement("button");
          button.className = `btn ${cssClass}`;
          button.textContent = cssClass;
          document.querySelector("main").append(button);
          const style = getComputedStyle(button);
          return [style.color, style.backgroundColor, style.borderTopColor];
        }""",
        css_class,
    )


@pytest.mark.parametrize(
    "css_class, colours",
    [
        ("btn-primary", [NAVY, ORANGE, ORANGE]),
        ("btn-success", [NAVY, ORANGE, ORANGE]),
        ("btn-secondary", [NAVY, WHITE, NAVY]),
        ("btn-outline-primary", [NAVY, WHITE, NAVY]),
        ("btn-outline-primary active", [WHITE, NAVY, NAVY]),
        ("btn-primary dropdown-toggle", [NAVY, WHITE, NAVY]),
        ("btn-danger", [DANGER, WHITE, DANGER]),
        ("btn-outline-danger", [DANGER, WHITE, DANGER]),
    ],
)
def test_button_classes_map_to_their_role(page, live_server, css_class, colours):
    _open_login(page, live_server, 1280)

    assert _button_colours(page, css_class) == colours


def test_a_button_that_repeats_per_table_row_is_not_the_main_action(page, live_server):
    _open_login(page, live_server, 1280)

    background = page.evaluate("""() => {
          const table = document.createElement("table");
          table.className = "table";
          table.innerHTML =
            '<tbody><tr><td><a class="btn btn-primary">Zum Spiel</a></td></tr></tbody>';
          document.querySelector("main").append(table);
          return getComputedStyle(table.querySelector(".btn")).backgroundColor;
        }""")

    assert background == WHITE


def test_fields_and_buttons_are_touch_sized_on_a_phone(page, live_server):
    _open_login(page, live_server, 390)

    heights = page.locator(
        "main .form-control:visible, main .btn:visible"
    ).evaluate_all(
        "(elements) => elements.map((el) => el.getBoundingClientRect().height)"
    )

    assert len(heights) >= 3, "the login form has two fields and a button"
    assert all(height >= 48 for height in heights), heights


def test_the_chat_widget_keeps_its_own_look(page, live_server):
    """The theme shares the page with the widget but must not restyle it."""
    _open_login(page, live_server, 1280)

    look = page.evaluate("""() => {
          const host = document.createElement("div");
          host.id = "help-chat";
          host.innerHTML = '<button class="btn btn-primary btn-sm">Senden</button>';
          document.body.append(host);
          const style = getComputedStyle(host.firstChild);
          return [style.backgroundColor, style.fontWeight, style.borderRadius];
        }""")

    assert look == ["rgb(13, 110, 253)", "400", "4px"]


def test_the_active_tab_in_a_card_header_is_readable(page, live_server):
    """Bootstrap repaints this tab white, which would hide its white text."""
    _open_login(page, live_server, 1280)

    colours = page.evaluate("""() => {
          const card = document.createElement("div");
          card.className = "card";
          card.innerHTML =
            '<div class="card-header"><ul class="nav nav-tabs card-header-tabs">' +
            '<li class="nav-item"><button class="nav-link active">Punkte</button></li>' +
            "</ul></div>";
          document.querySelector("main").append(card);
          const style = getComputedStyle(card.querySelector(".nav-link"));
          return [style.color, style.backgroundColor];
        }""")

    assert colours == [WHITE, NAVY]
