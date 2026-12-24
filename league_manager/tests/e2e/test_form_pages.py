"""Form pages at phone width: button rows that fit."""

import pytest
from django import forms
from playwright.sync_api import Page

from league_manager.tests.e2e.test_brand_theme import PHONE, _open, _render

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
