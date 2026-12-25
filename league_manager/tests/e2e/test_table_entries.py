"""``table-entries``: rows become entries below 768 px and stay rows above."""

import pytest

from league_manager.tests.e2e.test_brand_theme import DESKTOP, PHONE, _open, _unreadable
from league_manager.tests.table_entries import CASES, render

pytestmark = [
    pytest.mark.django_db(transaction=True),
    pytest.mark.query_assertion_exempt(
        "browser test: the requests run in the live server thread"
    ),
]

EDGE = {"width": 768, "height": 900}

# Position of each entry's parts; hidden tables and blank cells are left out.
ENTRIES = """(rows) => rows.filter((row) => row.checkVisibility()).map((row) => {
  const box = (e) => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; };
  const text = (e) => { const r = document.createRange(); r.selectNodeContents(e); return box(r); };
  const all = (selector) => [...row.querySelectorAll(selector)].filter((e) => e.checkVisibility());
  return {
    titles: all(".entry-title").map(text),
    below: Math.max(...all(".entry-title, .entry-main").map((e) => box(e)[3])),
    mains: all(".entry-main").map(text),
    details: all("td:not(.entry-blank, .entry-title, .entry-main), th").map(box),
    actions: all(".entry-actions > *").map(box),
    cut: all("td:not(.entry-blank), th").filter((e) => e.scrollWidth > e.clientWidth + 1).length,
  };
})"""

LABELS = """(cells) => {
  const contrast = (cell) => {
    const probe = document.createElement("span");
    probe.textContent = "x";
    probe.style.color = getComputedStyle(cell, "::before").color;
    cell.append(probe);
    const ratio = theme.textContrast(probe);
    probe.remove();
    return ratio;
  };
  return cells.filter((cell) => cell.checkVisibility())
    .map((cell) => [getComputedStyle(cell, "::before").content, contrast(cell)])
    .filter(([content]) => content !== "none");
}"""


def _show(page, live_server, case, size, *, empty=False):
    context = CASES[case].empty if empty else CASES[case].filled
    _open(page, live_server, render(CASES[case].template, context), size)
    return page.locator("main .table-entries > tbody > tr")


def _page_overflow(page, size):
    return page.evaluate("document.documentElement.scrollWidth") - size["width"]


@pytest.mark.parametrize("case", CASES)
def test_rows_are_readable_entries_on_a_phone(page, live_server, case):
    rows = _show(page, live_server, case, PHONE)

    assert _page_overflow(page, PHONE) == 0
    entries = rows.evaluate_all(ENTRIES)
    assert len(entries) >= 2
    for entry in entries:
        assert entry.pop("cut") == 0
        first_line_ends = entry.pop("below")
        assert len(entry["titles"]) == 1
        for left, _, right, _ in sum(entry.values(), []):
            assert left >= 0 and right <= PHONE["width"], entry
        assert all(top >= first_line_ends for _, top, _, _ in entry["details"])
        # Tab key and screen readers follow the markup, so the lines do, too.
        tops = [top for _, top, _, _ in entry["details"]]
        assert tops == sorted(tops)
        for main_left, *_ in entry["mains"]:
            assert entry["titles"][0][2] <= main_left
        assert all(bottom - top >= 44 for _, top, _, bottom in entry["actions"])


@pytest.mark.parametrize("case", CASES)
def test_values_and_labels_stay_readable_on_a_phone(page, live_server, case):
    rows = _show(page, live_server, case, PHONE)
    cells = page.locator(".table-entries > tbody > tr > *")

    for state in ("rest", "hover"):
        if state == "hover":
            rows.locator("visible=true").first.hover(position={"x": 4, "y": 4})
        assert _unreadable(page) == [], state
        labels = cells.evaluate_all(LABELS)
        assert labels
        # `/ ""` hides the label from screen readers, they have the header.
        assert all(content.endswith('/ ""') for content, _ in labels), labels
        assert min(contrast for _, contrast in labels) >= 4.5, state


@pytest.mark.parametrize("case", CASES)
def test_screen_readers_keep_the_table_on_a_phone(page, live_server, case):
    rows = _show(page, live_server, case, PHONE).locator("visible=true")
    table = page.get_by_role("table")

    headers = table.get_by_role("columnheader").count()
    cells = rows.first.locator("> :is(th, td)").evaluate_all("""(cells) => cells
          .filter((cell) => cell.checkVisibility())
          .reduce((sum, cell) => sum + cell.colSpan, 0)""")
    assert headers == cells
    assert rows.first.get_by_role("rowheader").count() >= 1


@pytest.mark.parametrize("case", CASES)
def test_a_table_without_rows_fits_a_phone(page, live_server, case):
    _show(page, live_server, case, PHONE, empty=True)

    assert _page_overflow(page, PHONE) == 0
    for cell in page.locator(".entry-empty").all():
        box = cell.bounding_box()
        assert box["width"] > 200 and box["x"] + box["width"] <= PHONE["width"]


@pytest.mark.parametrize("size", [EDGE, DESKTOP], ids=["768px", "1280px"])
@pytest.mark.parametrize("case", CASES)
def test_wider_screens_keep_the_table(page, live_server, case, size):
    rows = _show(page, live_server, case, size)

    table = page.locator("main .table-entries").first
    display = "(element) => getComputedStyle(element).display"
    assert table.evaluate(display) == "table"
    assert table.locator("> thead").evaluate(display) == "table-header-group"
    assert rows.first.evaluate(display) == "table-row"
    cells = rows.first.locator("> *")
    assert set(cells.evaluate_all("""(cells) => cells.map((cell) =>
              getComputedStyle(cell).display
              + getComputedStyle(cell, "::before").content)""")) == {"table-cellnone"}


def test_the_profile_link_moves_to_the_name_on_a_phone(page, live_server):
    links = _show(page, live_server, "statistics", PHONE).first.locator("a")
    assert [link.inner_text() for link in links.all() if link.is_visible()] == [
        "Alex Berger"
    ]

    page.set_viewport_size(DESKTOP)
    assert [link.inner_text() for link in links.all() if link.is_visible()] == ["1"]


def test_the_header_tooltips_can_be_read_on_a_phone(page, live_server):
    _show(page, live_server, "statistics", PHONE)
    details = page.locator("#statistics-table-without-external details")

    assert details.locator("summary").bounding_box()["height"] >= 44
    details.locator("summary").click()
    assert details.locator("dd").first.is_visible()
    assert _unreadable(page) == []
    assert _page_overflow(page, PHONE) == 0

    page.set_viewport_size(EDGE)
    assert not details.is_visible()


def test_a_printed_licence_check_shows_each_first_name_once(page, live_server):
    row = _show(page, live_server, "license check", PHONE).first
    page.emulate_media(media="print")

    assert row.inner_text().count("Alex") == 1
