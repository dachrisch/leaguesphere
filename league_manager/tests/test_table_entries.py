"""Wide tables on phones: markup of the converted tables, scroll wrappers, titles."""

import re
from pathlib import Path

import pytest
from django.template.loader import get_template

from league_manager.tests.table_entries import CASES, render, soup

pytestmark = [
    pytest.mark.django_db,
    pytest.mark.query_assertion_exempt(
        "template markup test: the only queries are those of the site header"
    ),
]


def _text(element) -> str:
    return " ".join(element.get_text(" ").split())


def _tables(case, context):
    tables = soup(render(CASES[case].template, context)).select("main table")
    assert tables, case
    assert all("table-entries" in table["class"] for table in tables), case
    return tables


def _columns(row):
    """Each cell with the index of the column it starts in."""
    start = 0
    for cell in row.find_all(["th", "td"], recursive=False):
        yield start, cell
        start += int(cell.get("colspan", 1))


@pytest.mark.parametrize("case", CASES)
def test_every_data_cell_carries_its_column_header_as_label(case):
    for table in _tables(case, CASES[case].filled):
        headers = [_text(header) for header in table.select("thead th")]
        rows = table.select("tbody > tr")
        assert rows
        for row in rows:
            for column, cell in _columns(row):
                if "colspan" not in cell.attrs:
                    assert cell.get("data-label", "") == headers[column], cell


@pytest.mark.parametrize("case", CASES)
def test_converted_tables_keep_their_semantics_without_table_display(case):
    for table in _tables(case, CASES[case].filled):
        assert table["role"] == "table"
        assert {group["role"] for group in table.select("thead, tbody")} == {"rowgroup"}
        assert {row["role"] for row in table.select("tr")} == {"row"}
        headers = table.select("thead th")
        assert {header["role"] for header in headers} == {"columnheader"}
        for row in table.select("tbody > tr"):
            assert len(row.select(".entry-title[role=rowheader]")) == 1, row
            assert len(row.select(".entry-main")) <= 1, row
            for column, cell in _columns(row):
                assert cell["role"] in {"cell", "rowheader"}, cell
                # A column that is gone on phones takes its header with it.
                hidden = "entry-hide" in cell.get("class", [])
                assert hidden == ("entry-hide" in headers[column].get("class", []))


@pytest.mark.parametrize("case", CASES)
def test_a_table_without_rows_says_so_in_one_full_width_cell(case):
    for table in _tables(case, CASES[case].empty):
        for cell in table.select("tbody td"):
            assert "entry-empty" in cell["class"]
            assert int(cell["colspan"]) == len(table.select("thead th"))


def test_statistics_drop_empty_positions_and_link_the_name_on_phones():
    table = _tables("statistics", CASES["statistics"].filled)[0]
    first = table.select_one("tbody > tr")

    blank = {
        cell["data-label"]: "entry-blank" in cell["class"]
        for cell in first.select(".entry-inline")
    }
    assert blank == {
        "Referee": False,
        "Down Judge": True,
        "Field Judge": True,
        "Side Judge": True,
        "Extern": True,
    }
    desktop, phone = (first.select_one(f"{cell} a") for cell in ("th", ".entry-title"))
    assert phone["href"] == desktop["href"]
    assert "d-md-none" in phone["class"]


def test_statistics_explain_on_phones_what_the_header_tooltips_say():
    page = soup(render(CASES["statistics"].template, CASES["statistics"].filled))

    tables = page.select(".statistics-table")
    assert len(tables) == 2
    for table in tables:
        details = table.select_one("details")
        assert {"d-md-none", "d-print-none"} <= set(details["class"])
        assert _text(details.summary) == "Was bedeuten die Angaben?"
        tooltips = table.select("thead [data-bs-title]")
        assert [_text(text) for text in details.select("dd")] == [
            tooltip["data-bs-title"] for tooltip in tooltips
        ]
        assert [_text(name) for name in details.select("dt")] == [
            _text(tooltip) for tooltip in tooltips
        ]


@pytest.mark.parametrize("case", ["statistics", "association"])
def test_a_missing_team_leaves_no_empty_line(case):
    table = _tables(case, CASES[case].filled)[0]

    teams = table.select("tbody [data-label=Team]")
    assert ["entry-blank" in cell.get("class", []) for cell in teams] == [
        not _text(cell) for cell in teams
    ]
    assert not _text(teams[-1])


def test_licence_check_prints_the_first_name_once():
    table = _tables("license check", CASES["license check"].filled)[0]

    assert "d-print-none" in table.select_one(".entry-title span")["class"]


SCROLLING = [
    "roster/roster_list.html",
    "roster/import_preview.html",
    "roster/season_carryover.html",
    "roster/player_history.html",
    "roster/pass_number_decide.html",
    "Teamdetail.html",
    "club_detail.html",
    "uploadplayerscsv.html",
    "showTeams.html",
    "team_leave_rename_detail.html",
    "gamedays/wizard_form/gameinfos.html",
]


@pytest.mark.parametrize("template", SCROLLING)
def test_wide_tables_scroll_on_their_own(template):
    source = Path(get_template(template).origin.name).read_text()

    wrapped = re.findall(r'<div class="table-responsive[^"]*">\s*<table', source)
    assert len(wrapped) == source.count("<table") > 0


TITLES = {
    "leaguetable/overview_table.html": "Gesamttabelle",
    "roster/playerlist_transfer_list.html": "Transfers",
    "roster/forms/playerlist_form.html": "Erstellen der Rosterliste von AnonymousUser",
    "roster/forms/playerlist_transfer_form.html": "Transfer",
    "roster/forms/playerlist_leave_form.html": "verlässt das Team",
    "roster/forms/playerban_form.html": "Sperre verhängen",
    "roster/forms/playerban_override_form.html": "Sperre anpassen",
    "roster/pass_number_decide.html": "Änderungsantrag entscheiden",
    "gamedays/gameday_create_chooser.html": None,
}


@pytest.mark.parametrize("template", TITLES)
def test_page_has_one_h1(template):
    # The site header is outside of <main> and brings no h1 of its own.
    page = soup(render(template, {"form": ""}))

    (title,) = page.select("h1")
    assert title.find_parent("main")
    assert not title.find_parent(role="button")
    assert _text(title) and TITLES[template] in (None, _text(title))


@pytest.mark.parametrize("case", CASES)
def test_converted_page_has_one_h1(case):
    page = soup(render(CASES[case].template, CASES[case].filled))

    (title,) = page.select("h1")
    assert title.find_parent("main") and _text(title)
