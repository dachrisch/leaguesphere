"""Form pages at phone width: button rows that fit and Select2 fields."""

import pytest
from dal import autocomplete
from django import forms
from playwright.sync_api import Page

from gamedays.models import Team
from league_manager.tests.e2e.test_brand_theme import (
    DESKTOP,
    PHONE,
    WHITE,
    _colours,
    _open,
    _render,
    _unreadable,
)

pytestmark = [
    pytest.mark.django_db(transaction=True),
    pytest.mark.query_assertion_exempt(
        "browser test: the requests run in the live server thread"
    ),
]

TEAM = {"pk": 1, "description": "Rhein-Neckar Bandits Mannheim"}
BUTTON_ROWS = {
    "roster/pass_number_form.html": {
        "object": {"team": TEAM, "player": {"pass_number": 123456}},
        "form": forms.Form(),
        "cancel_url": "/",
    },
    "club_edit.html": {
        "club": {"name": "Mannheim", "slug": "mannheim"},
        "form": forms.Form(),
        "ui_labels": {},
    },
    "team_leave_rename_detail.html": {
        "leave_request": {"team": TEAM, "status": "pending"},
        "can_decide": True,
    },
}


@pytest.mark.parametrize("template", BUTTON_ROWS)
def test_both_buttons_of_a_form_row_fit_a_phone(page: Page, live_server, template):
    _open(page, live_server, _render(template, BUTTON_ROWS[template]), PHONE)

    row = page.locator("main form .d-flex:has(> .btn)").last
    edges = row.locator("> .btn").evaluate_all("""(buttons) => buttons.map((b) => {
          const { left, right, width } = b.getBoundingClientRect();
          return [left, right, width];
        })""")

    assert len(edges) == 2
    assert all(left >= 0 and right <= PHONE["width"] for left, right, _ in edges), edges
    assert edges[0][2] > edges[1][2], "the main action takes the remaining width"
    assert page.evaluate("document.documentElement.scrollWidth") == PHONE["width"]


class TeamsForm(forms.Form):
    text = forms.CharField(disabled=True)
    team = forms.ModelChoiceField(
        queryset=Team.objects.none(), widget=autocomplete.ModelSelect2(url="/dal/team")
    )
    locked = forms.ModelChoiceField(
        queryset=Team.objects.none(),
        widget=autocomplete.ModelSelect2(url="/dal/team"),
        disabled=True,
    )
    teams = forms.ModelMultipleChoiceField(
        queryset=Team.objects.none(),
        widget=autocomplete.ModelSelect2Multiple(url="/dal/team"),
    )
    name = forms.CharField()


@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_select2_fields_look_like_the_other_fields(page: Page, live_server, size):
    html = _render("roster/forms/playerlist_form.html", {"form": TeamsForm()})
    _open(page, live_server, html, size)
    page.locator("#div_id_teams .select2-selection").wait_for()

    def look(selector):
        return page.locator(selector).evaluate("""(element) => {
              const style = getComputedStyle(element);
              return [
                Math.round(element.getBoundingClientRect().height),
                style.borderTopColor, style.borderTopWidth,
                style.borderTopLeftRadius, style.backgroundColor,
              ];
            }""")

    field = look("#id_name")
    assert field[0] == (48 if size == PHONE else 42)
    assert look("#div_id_team .select2-selection") == field
    assert look("#div_id_teams .select2-selection") == field
    assert look("#div_id_locked .select2-selection") == look("#id_text")
    assert _colours(page, "#div_id_team .select2-selection")[1] == WHITE
    assert _unreadable(page) == []

    page.locator("#id_text").evaluate("(element) => element.focus()")
    for name in ("team", "teams"):
        page.locator(f"#div_id_{name} .select2-selection").evaluate("""(element) => {
              const target = element.querySelector("input") || element;
              target.focus({ focusVisible: true });
            }""")
        ring = page.locator(f"#div_id_{name} .select2-selection").evaluate(
            "theme.outlineContrast"
        )
        assert ring >= 3, name
