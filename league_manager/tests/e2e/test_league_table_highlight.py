"""The league table highlights search hits without running names as HTML."""

import pytest
from django.template.loader import render_to_string
from playwright.sync_api import Page, expect

ALPINE = "https://unpkg.com/alpinejs"
# HTML, a character reference, both quotes and a JavaScript template expression.
NAME = '<img src=x onerror=window.injected=1> Lions & Bears\'s "${window.injected=2}"'


@pytest.fixture
def table(page: Page):
    html = render_to_string(
        "leaguetable/league_table.html",
        {"info": {"table": [{"team__description": NAME}]}},
    )
    page.set_content(f"{html}<script src='{ALPINE}'></script>")
    return page


def test_a_team_name_is_shown_as_text_with_and_without_a_search(table: Page):
    cell = table.locator("tbody td", has_text="Lions")
    expect(cell).to_contain_text(NAME)

    # Hits across special characters are marked, the rest stays text.
    for search, hit in (("lions & b", "Lions & B"), ("<img", "<img"), ("amp", None)):
        table.locator("input").fill(search)
        if hit:
            expect(cell.locator("mark")).to_have_text(hit)
        else:
            expect(table.locator("tbody mark")).to_have_count(0)

    assert table.locator("tbody img").count() == 0
    assert table.evaluate("window.injected") is None
