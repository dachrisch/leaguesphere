"""The score board stays readable at every width (#3423)."""

import pytest
from playwright.sync_api import Page, expect

from test_scorecard_v2_layout import TRACKING_SIZES, _start_with_entries

BOARD_OVERLAPS = """() => {
  const found = [];
  for (const team of document.querySelectorAll('.board .team')) {
    const parts = ['.teamlogo', '.tname', '.poss', '.timeoutdots']
      .map(selector => team.querySelector(selector))
      .concat(document.querySelector('.board .clock'))
      .filter(Boolean)
      .map(e => ({ name: e.className, r: e.getBoundingClientRect() }));
    parts.forEach((a, i) => parts.slice(i + 1).forEach(b => {
      if (a.r.left < b.r.right - 1 && b.r.left < a.r.right - 1 &&
          a.r.top < b.r.bottom - 1 && b.r.top < a.r.bottom - 1) {
        found.push(a.name + ' / ' + b.name);
      }
    }));
  }
  return found;
}"""


@pytest.mark.django_db(transaction=True)
# query-assertion-exempt: browser layout check, not a query budget
def test_scorecard_v2_board_keeps_team_names_readable(live_server, page: Page):
    """Crest, name, ball badge, timeout circles and score never overlap (#3423)."""
    _start_with_entries(page, live_server.url, 0)
    for side, name in (("home", "Phoenix United"), ("away", "Stellar Hawks")):
        page.locator(f".board .team.{side} .tname").evaluate(
            "(e, name) => { e.textContent = name; }", name
        )

    for width, height, _fits in TRACKING_SIZES:
        size = (width, height)
        page.set_viewport_size({"width": width, "height": height})
        for side in ("home", "away"):
            page.locator(f".board .team.{side} .teamball").click()
            expect(page.locator(f".board .team.{side} .poss")).to_be_visible()
            assert page.evaluate(BOARD_OVERLAPS) == [], (size, side)
            for team in ("home", "away"):
                name = page.locator(f".board .team.{team} .tname")
                assert name.evaluate("e => e.scrollHeight <= e.clientHeight + 3"), size
                dots = page.locator(f".board .team.{team} .timeoutdots").bounding_box()
                pick = page.locator(f".board .team.{team} .teamball").bounding_box()
                assert min(dots["width"], dots["height"]) >= 44, (size, dots)
                assert min(pick["width"], pick["height"]) >= 44, (size, pick)
